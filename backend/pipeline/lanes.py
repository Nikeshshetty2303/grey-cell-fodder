from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Self

from ..config.domains import Lane, LaneWeights, QualityConfig
from ..model.content import ContentItem
from ..model.history import SeenInfo, history_key
from ..model.judgment import Judgment
from ..model.sources import SourceWeight
from .affinity import Preferences
from .quality import hype_score, percentiles, repeat_penalty, term_matches
from .ranking import Candidate, matching_topics

# A video returned by one of the domain's concept searches was already judged relevant by
# the search engine, even when the title shares no words with the concept terms.
SEARCH_PRIOR = 0.25
# A curated source was picked for the domain, so its items start with some relevance.
CURATED_PRIOR = 0.25
ANCHOR_MISS_NOISE = 0.4
BLOCKED_TERM_NOISE = 0.6
# A followed source's item the judge found unwanted stays, but well down the lane.
UNWANTED_NOISE = 0.5
# How far a source or topic the reader always likes, or always rejects, moves an item.
SOURCE_AFFINITY_WEIGHT = 0.5
TOPIC_AFFINITY_WEIGHT = 0.3
# The most penalty that skipping items as too basic or too advanced can add or remove.
DEPTH_LEAN_WEIGHT = 0.4
# Each item already picked from a provider costs the next one this much, so one busy source
# cannot fill the feed. Replaces per-source caps.
SOURCE_SPREAD = 0.15
# Anchor terms only guess at relevance, so while the judge is on, an item that misses them waits
# for a reading instead of being dropped. A cap per run keeps a backlog from using up the budget.
RECHECK_LIMIT = 40
WEIGHT_SCORE: dict[SourceWeight, float] = {"more": 0.3, "normal": 0.0, "less": -0.3}


@dataclass
class RankingContext:
    lanes: list[Lane]
    quality: QualityConfig
    topics: dict[str, list[str]]
    history: dict[tuple[str, str], SeenInfo]
    target_names: dict[str, str]
    curated: frozenset[str] = frozenset()  # IDs of pre-vetted pool targets
    judgments: dict[tuple[str, str], Judgment] = field(default_factory=dict)
    preferences: Preferences = field(default_factory=Preferences)
    scale: int = 1  # lane maximums multiply by this: feed size / 20
    # When the judge can read new items this run, unjudged discoveries must wait for a reading
    # to clear the bar. Without it, the heuristics decide as before.
    judging: bool = False
    source_weights: dict[str, float] = field(default_factory=dict)

    @classmethod
    def build(
        cls,
        lanes: list[Lane],
        quality: QualityConfig,
        topics: dict[str, list[str]],
        history: dict[tuple[str, str], SeenInfo],
        target_names: dict[str, str],
        feed_size: int,
        curated: frozenset[str] = frozenset(),
        judgments: dict[tuple[str, str], Judgment] | None = None,
        preferences: Preferences | None = None,
        source_weights: dict[str, SourceWeight] | None = None,
    ) -> Self:
        # A domain without lanes still gets a sensible single list.
        return cls(
            lanes or [fallback_lane(feed_size)],
            quality,
            topics,
            history,
            target_names,
            curated,
            judgments or {},
            preferences or Preferences(),
            max(1, round(feed_size / 20)),
            source_weights={k: WEIGHT_SCORE[v] for k, v in (source_weights or {}).items()},
        )


def fallback_lane(slots: int) -> Lane:
    return Lane(
        id="feed",
        name="Feed",
        slots=slots,
        weights=LaneWeights(relevance=0.6, freshness=0.6, trust=0.4, engagement=0.3),
    )


@dataclass
class _Entry:
    candidate: Candidate
    followed: bool
    relevance: float
    matched: list[str]
    noise: float
    repeat: float
    curated: bool = False
    # (fit + substance) / 10 from the judge. Unjudged items sit in the middle.
    quality: float = 0.5
    # Bonus or penalty from what the reader did with this source and these topics before.
    affinity: float = 0.0
    judgment: Judgment | None = None
    # Missed the anchor terms, so only a judgment can keep it.
    unanchored: bool = False
    # Percentile within the provider, by basis. A missing signal is neutral.
    engagement: dict[str, float] = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)


def _depth_penalty(depth: str, ctx: RankingContext) -> float:
    base = ctx.quality.depth_penalty.get(depth, 0.0)
    lean = ctx.preferences.depth_lean
    if depth == "intro":
        return max(0.0, base + DEPTH_LEAN_WEIGHT * lean)
    if depth == "advanced":
        return base + DEPTH_LEAN_WEIGHT * max(0.0, -lean)
    return base


def _prepare(
    candidate: Candidate,
    ctx: RankingContext,
    drops: Counter[str] | None = None,
    *,
    reading: bool = False,
) -> _Entry | None:
    """Apply the gates. Returns None when the item should not be shown at all.

    `drops` counts why items were removed, for the run's funnel. `reading` keeps unjudged
    anchor misses that the judge is about to read.
    """

    def drop(reason: str) -> _Entry | None:
        if drops is not None:
            drops[reason] += 1
        return None

    quality = ctx.quality
    item = candidate.item
    # Only a source the reader chose counts as followed. A curated pool faces the gates.
    followed = bool(candidate.targets - ctx.curated)
    curated = bool(candidate.targets) and not followed
    text = f"{item.title} {item.snippet or ''}"
    if "#shorts" in text.casefold():
        return drop("short video")
    duration = item.signals.duration_seconds if item.signals else None
    if duration is not None and duration < quality.min_video_seconds:
        return drop("short video")
    key = history_key(item.provider, item.external_id, str(item.url))
    repeat = repeat_penalty(ctx.history.get(key), quality.max_repeat_views)
    if repeat is None:
        return drop("already seen or used")

    if item.provider == "youtube" and quality.min_video_views:
        views = item.youtube_statistics.view_count if item.youtube_statistics else None
        if views is None or views < quality.min_video_views:
            return drop("too few views")

    # A lab blog's descriptions always mention AI, so judge a curated source by its title.
    anchor_text = item.title if curated else text
    off_topic = bool(quality.anchors) and not term_matches(anchor_text, quality.anchors)
    # Titles only: a long description can mention a blocked term in passing.
    blocked = bool(term_matches(item.title, quality.negatives))
    hype = hype_score(item.title, quality.hype_patterns)
    judgment = ctx.judgments.get((item.provider, item.external_id))
    unanchored = not followed and off_topic and not blocked and hype < quality.hype_drop
    recheck = unanchored and (judgment is not None or (reading and ctx.judging))
    if recheck:
        off_topic = False
    if not followed and (off_topic or blocked or hype >= quality.hype_drop):
        return drop("off-topic" if off_topic else "blocked word" if blocked else "hype title")
    noise = min(1.0, ANCHOR_MISS_NOISE * off_topic + BLOCKED_TERM_NOISE * blocked + hype)

    in_title = matching_topics(item.title, ctx.topics)
    in_snippet = matching_topics(item.snippet or "", ctx.topics)
    relevance = min(1.0, 0.5 * len(in_title) + 0.25 * len(in_snippet - in_title))
    if candidate.discovery_position is not None:
        relevance = min(1.0, relevance + SEARCH_PRIOR)
    if curated:
        relevance = min(1.0, relevance + CURATED_PRIOR)
    matched = [topic for topic in ctx.topics if topic in in_title | in_snippet]

    quality_score = 0.5
    if judgment is not None:
        # The judge read the item. The keyword checks above only guessed.
        # A pitch with real substance stays, and so does release news, which is promotional
        # by nature but is exactly what the What's new lane is for.
        # Launch posts are short, introductory, and promotional by nature, which is exactly
        # what What's new is for. The thin-content rules are for tutorials and essays.
        announcement = judgment.format in ("release", "news")
        thin_pitch = judgment.vendor_pitch and judgment.substance <= 2 and not announcement
        unwanted = thin_pitch or judgment.fit <= 1 or judgment.hype >= 4
        thin_intro = judgment.depth == "intro" and judgment.substance <= 2 and not announcement
        weak = judgment.fit < quality.min_discovery_fit or (quality.drop_thin_intro and thin_intro)
        if (unwanted or weak) and not followed:
            return drop("judge: poor fit")
        depth = 0.0 if announcement else _depth_penalty(judgment.depth, ctx)
        noise = min(1.0, noise + UNWANTED_NOISE * unwanted + depth)
        relevance = judgment.fit / 5
        quality_score = (judgment.fit + judgment.substance) / 10
    affinity = SOURCE_AFFINITY_WEIGHT * ctx.preferences.source(
        item
    ) + TOPIC_AFFINITY_WEIGHT * ctx.preferences.topic(matched)
    affinity += ctx.source_weights.get(item.provider, 0.0)
    return _Entry(
        candidate,
        followed,
        relevance,
        matched,
        noise,
        repeat,
        curated,
        quality_score,
        affinity,
        judgment,
        unanchored,
    )


def _raw_engagement(item: ContentItem, now: datetime) -> tuple[float, float, float | None] | None:
    """Per-day rate, total, and like ratio, from points or YouTube stats."""
    # Avoid extrapolating a few minutes of attention into a full day's engagement.
    days = max(1.0, (now - item.published_at).total_seconds() / 86_400)
    signals = item.signals
    points = signals.points if signals and signals.points is not None else None
    if points is None and signals and signals.discussion_points is not None:
        points = signals.discussion_points
    if points is not None:
        return points / days, float(points), None
    stats = item.youtube_statistics
    views = stats.view_count if stats else None
    if stats is None or views is None:
        return None
    # A like ratio from a handful of views says nothing, so it needs some audience.
    ratio = stats.like_count / views if stats.like_count is not None and views >= 1000 else None
    return views / days, float(views), ratio


def _apply_engagement(entries: list[_Entry], now: datetime) -> None:
    """Percentiles are taken within a provider, because points and views are not comparable."""
    by_provider: dict[str, dict[int, tuple[float, float, float | None]]] = {}
    for index, entry in enumerate(entries):
        raw = _raw_engagement(entry.candidate.item, now)
        if raw is not None:
            by_provider.setdefault(entry.candidate.item.provider, {})[index] = raw
    for raws in by_provider.values():
        rate = percentiles({index: raw[0] for index, raw in raws.items()})
        total = percentiles({index: raw[1] for index, raw in raws.items()})
        ratio = percentiles({i: raw[2] for i, raw in raws.items() if raw[2] is not None})
        for index in raws:
            entries[index].engagement["rate"] = rate[index]
            # Evergreen content is judged by how many watched it and how many of them liked it.
            entries[index].engagement["total"] = (
                (total[index] + ratio[index]) / 2 if index in ratio else total[index]
            )


def _over_bar(entry: _Entry, ctx: RankingContext) -> bool:
    """Whether an item has earned a place beyond a lane's minimum."""
    if entry.judgment is not None:
        bar = ctx.quality.bar_fit_followed if entry.followed else ctx.quality.bar_fit
        return entry.judgment.fit >= bar
    return entry.followed or not ctx.judging


def _eligible(entry: _Entry, lane: Lane, now: datetime, *, relaxed: bool = False) -> bool:
    """`relaxed` lets unjudged items in without keyword relevance, so the judge can read them."""
    item = entry.candidate.item
    # Without a cutoff a lane borrows old leftovers to fill its slots.
    if lane.max_age_days is not None and (now - item.published_at).days > lane.max_age_days:
        return False
    if lane.providers and item.provider not in lane.providers:
        return False
    if lane.content_types and item.content_type not in lane.content_types:
        return False
    # Releases and news belong in What's new even when a scarcer lane fills first.
    if entry.judgment is not None and entry.judgment.format in lane.exclude_formats:
        return False
    return (
        entry.followed
        or entry.relevance >= lane.min_relevance
        or (relaxed and entry.judgment is None)
    )


def _score(entry: _Entry, lane: Lane, now: datetime) -> float:
    item = entry.candidate.item
    weights = lane.weights
    age_days = max(0.0, (now - item.published_at).total_seconds()) / 86_400
    in_title = term_matches(item.title, lane.cues)
    in_snippet = term_matches(item.snippet or "", lane.cues)
    cue = min(1.0, 0.5 * len(in_title) + 0.25 * len(in_snippet - in_title))
    return (
        weights.relevance * entry.relevance
        + weights.freshness * 2 ** (-age_days / lane.half_life_days)
        + weights.trust * entry.followed
        + weights.engagement * entry.engagement.get(lane.engagement_basis, 0.5)
        + weights.cue * cue
        + weights.quality * entry.quality
        - weights.noise * entry.noise
        - weights.repeat * entry.repeat
        + entry.affinity
    )


def _fill(
    lane: Lane, pool: list[_Entry], ctx: RankingContext, counts: Counter[str]
) -> list[_Entry]:
    """Take every item over the bar, best first, up to the lane's maximum; then top up to its
    minimum from below the bar. Each pick makes the next one from that provider cost more."""
    most = lane.slots * ctx.scale
    target_cap = lane.max_per_target * ctx.scale
    picked: list[_Entry] = []
    per_target: Counter[str] = Counter()
    remaining = list(pool)

    def room(entry: _Entry) -> bool:
        target = min(entry.candidate.targets, default=None)
        return target is None or per_target[target] < target_cap

    def value(entry: _Entry) -> tuple[float, datetime]:
        spread = SOURCE_SPREAD * counts[entry.candidate.item.provider]
        return entry.scores[lane.id] - spread, entry.candidate.item.published_at

    for wanted, over_bar_only in ((most, True), (min(lane.min_slots, most), False)):
        while len(picked) < wanted:
            options = [
                entry
                for entry in remaining
                if room(entry) and (not over_bar_only or _over_bar(entry, ctx))
            ]
            if not options:
                break
            entry = max(options, key=value)
            remaining.remove(entry)
            picked.append(entry)
            counts[entry.candidate.item.provider] += 1
            if target := min(entry.candidate.targets, default=None):
                per_target[target] += 1
    return sorted(picked, key=lambda entry: entry.scores[lane.id], reverse=True)


POINTS_LABEL = {"hacker_news": "points on Hacker News", "hf_papers": "upvotes on Hugging Face"}


def _drop_duplicate_papers(entries: list[_Entry]) -> list[_Entry]:
    """One paper can arrive from arXiv and Hugging Face. Keep the one with upvotes."""
    best: dict[tuple[str, str], _Entry] = {}
    for entry in entries:
        item = entry.candidate.item
        key = history_key(item.provider, item.external_id, str(item.url))
        if key not in best or item.provider == "hf_papers":
            best[key] = entry
    return list(best.values())


def _source_name(entry: _Entry, ctx: RankingContext, *, curated: bool) -> str | None:
    wanted = (
        entry.candidate.targets & ctx.curated if curated else entry.candidate.targets - ctx.curated
    )
    return next((ctx.target_names[t] for t in sorted(wanted) if t in ctx.target_names), None)


def _reasons(entry: _Entry, ctx: RankingContext) -> list[str]:
    # The first reason always says how the item reached the feed. The web UI reads it.
    item = entry.candidate.item
    if entry.followed:
        name = _source_name(entry, ctx, curated=False)
        reasons = [f"You follow {name}" if name else "From a source you follow"]
    elif entry.curated:
        name = _source_name(entry, ctx, curated=True)
        reasons = [f"From {name}" if name else "From a curated source"]
    else:
        reasons = [f"Discovery · {item.discovery_topic}" if item.discovery_topic else "Discovery"]
    label = POINTS_LABEL.get(item.provider)
    if item.provider == "youtube" and item.youtube_statistics:
        views = item.youtube_statistics.view_count
        if views is not None:
            reasons.append(f"{views:,} views at selection")
    if label and item.signals and item.signals.points is not None:
        reasons.append(f"{item.signals.points:,} {label}")
    elif item.signals and item.signals.discussion_points:
        reasons.append(f"Discussed on Hacker News ({item.signals.discussion_points:,} points)")
    if entry.matched:
        reasons.append("Covers " + ", ".join(entry.matched[:2]))
    return reasons


def _scored(
    candidates: list[Candidate], ctx: RankingContext, now: datetime, *, relaxed: bool = False
) -> dict[str, list[_Entry]]:
    """Gate the candidates and score every survivor for each lane it may enter."""
    entries = _drop_duplicate_papers(
        [entry for candidate in candidates if (entry := _prepare(candidate, ctx))]
    )
    _apply_engagement(entries, now)
    eligible: dict[str, list[_Entry]] = {}
    for lane in ctx.lanes:
        eligible[lane.id] = [
            entry for entry in entries if _eligible(entry, lane, now, relaxed=relaxed)
        ]
        for entry in eligible[lane.id]:
            entry.scores[lane.id] = _score(entry, lane, now)
    return eligible


def shortlist(
    candidates: list[Candidate],
    ctx: RankingContext,
    now: datetime,
    *,
    per_lane: int = 3,
    limit: int = 60,
) -> list[Candidate]:
    """The candidates most likely to be shown, worth reading closely before allocation.

    Lanes take turns, so a lane late in the profile is not crowded out by the limit. Unjudged
    items enter without keyword relevance: a paper can matter without sharing a topic's words,
    and only a reading tells. Unread anchor misses follow, so they never take the place
    of a likelier candidate.
    """
    eligible = _scored(candidates, ctx, now, relaxed=True)
    ranked = [
        sorted(eligible[lane.id], key=lambda entry: entry.scores[lane.id], reverse=True)[
            : lane.slots * ctx.scale * per_lane
        ]
        for lane in ctx.lanes
    ]
    picks: dict[int, Candidate] = {}
    for position in range(max((len(entries) for entries in ranked), default=0)):
        for entries in ranked:
            if position < len(entries) and len(picks) < limit * ctx.scale:
                picks.setdefault(id(entries[position].candidate), entries[position].candidate)
    return list(picks.values()) + _rechecks(candidates, ctx, now)


def _rechecks(candidates: list[Candidate], ctx: RankingContext, now: datetime) -> list[Candidate]:
    """The newest unread anchor misses that a lane could take."""
    misses = [
        entry.candidate
        for candidate in candidates
        if (entry := _prepare(candidate, ctx, reading=True))
        and entry.unanchored
        and entry.judgment is None
        and any(_eligible(entry, lane, now, relaxed=True) for lane in ctx.lanes)
    ]
    misses.sort(key=lambda candidate: candidate.item.published_at, reverse=True)
    return misses[: RECHECK_LIMIT * ctx.scale]


def allocate(candidates: list[Candidate], ctx: RankingContext, now: datetime) -> list[Candidate]:
    """Gate the candidates, score them per lane, and fill each lane.

    The lane with the fewest eligible candidates fills first, so a scarce lane such as
    research is not starved by broader lanes. Results come back in lane order, and every
    item carries its lane and the reasons it was chosen.
    """
    eligible = _scored(candidates, ctx, now)
    order = sorted(
        range(len(ctx.lanes)), key=lambda index: (len(eligible[ctx.lanes[index].id]), index)
    )
    taken: set[int] = set()
    counts: Counter[str] = Counter()
    chosen: dict[str, list[_Entry]] = {}
    for index in order:
        lane = ctx.lanes[index]
        pool = [entry for entry in eligible[lane.id] if id(entry) not in taken]
        chosen[lane.id] = _fill(lane, pool, ctx, counts)
        taken.update(id(entry) for entry in chosen[lane.id])

    selected: list[Candidate] = []
    for lane in ctx.lanes:
        for entry in chosen[lane.id]:
            item = entry.candidate.item
            entry.candidate.item = item.model_copy(
                update={
                    "lane": lane.id,
                    "reasons": _reasons(entry, ctx),
                    "judgment": ctx.judgments.get((item.provider, item.external_id)),
                }
            )
            selected.append(entry.candidate)
    return selected


def explain_run(
    candidates: list[Candidate],
    ctx: RankingContext,
    now: datetime,
    selected: list[Candidate],
) -> dict[str, object]:
    """Where every candidate ended up, so a run can show where items were lost."""
    drops: Counter[str] = Counter()
    entries = [entry for candidate in candidates if (entry := _prepare(candidate, ctx, drops))]
    kept = _drop_duplicate_papers(entries)
    if len(kept) < len(entries):
        drops["same paper twice"] += len(entries) - len(kept)
    chosen = {id(candidate) for candidate in selected}
    cut: Counter[str] = Counter()
    cut_fit: Counter[str] = Counter()
    no_lane = 0
    for entry in kept:
        if id(entry.candidate) in chosen:
            continue
        if not any(_eligible(entry, lane, now) for lane in ctx.lanes):
            no_lane += 1
            continue
        cut["lane full" if _over_bar(entry, ctx) else "below the bar"] += 1
        if entry.judgment is not None:
            cut_fit[str(entry.judgment.fit)] += 1
    return {
        "found": dict(Counter(candidate.item.provider for candidate in candidates)),
        "dropped": dict(drops),
        "passed": len(kept),
        "judged": sum(1 for entry in kept if entry.judgment is not None),
        "no_lane": no_lane,
        "cut": dict(cut),
        "cut_fit": dict(cut_fit),
        "shown": len(selected),
    }


def snapshot(
    candidates: list[Candidate],
    ctx: RankingContext,
    now: datetime,
) -> dict[str, object]:
    """Everything the lane stage used, so a ranker can be replayed on this run offline."""
    rows = []
    for candidate in candidates:
        item = candidate.item
        key = history_key(item.provider, item.external_id, str(item.url))
        judgment = ctx.judgments.get((item.provider, item.external_id))
        seen = ctx.history.get(key)
        rows.append(
            {
                "item": item.model_dump(mode="json", exclude={"lane", "reasons", "judgment"}),
                "targets": sorted(candidate.targets),
                "discovery_topic": candidate.discovery_topic,
                "discovery_position": candidate.discovery_position,
                "judgment": judgment.model_dump(mode="json") if judgment else None,
                "history": asdict(seen) if seen else None,
            }
        )
    return {
        "now": now.isoformat(),
        "scale": ctx.scale,
        "judging": ctx.judging,
        "source_weights": ctx.source_weights,
        "lanes": [lane.model_dump(mode="json") for lane in ctx.lanes],
        "quality": ctx.quality.model_dump(mode="json"),
        "topics": ctx.topics,
        "target_names": ctx.target_names,
        "curated": sorted(ctx.curated),
        "preferences": asdict(ctx.preferences),
        "candidates": rows,
    }

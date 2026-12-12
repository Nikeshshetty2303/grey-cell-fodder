import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Self

from ..config.domains import Lane, LaneWeights, QualityConfig
from ..model.content import ContentItem
from ..model.history import SeenInfo
from ..model.judgment import Judgment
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

    @classmethod
    def build(
        cls,
        lanes: list[Lane],
        quality: QualityConfig,
        topics: dict[str, list[str]],
        history: dict[tuple[str, str], SeenInfo],
        target_names: dict[str, str],
        default_slots: int,
        curated: frozenset[str] = frozenset(),
        judgments: dict[tuple[str, str], Judgment] | None = None,
        preferences: Preferences | None = None,
    ) -> Self:
        # A domain without lanes still gets a sensible single list.
        return cls(
            lanes or [fallback_lane(default_slots)],
            quality,
            topics,
            history,
            target_names,
            curated,
            judgments or {},
            preferences or Preferences(),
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


def _new_from_established_channel(item: ContentItem, quality: QualityConfig, now: datetime) -> bool:
    if (now - item.published_at).days >= 1:
        return False
    if not quality.new_video_min_subscribers:
        return True
    subscribers = item.signals.subscribers if item.signals else None
    return subscribers is not None and subscribers >= quality.new_video_min_subscribers


def _prepare(candidate: Candidate, ctx: RankingContext, now: datetime) -> _Entry | None:
    """Apply the gates. Returns None when the item should not be shown at all."""
    quality = ctx.quality
    item = candidate.item
    # Only a source the reader chose counts as followed. A curated pool faces the gates.
    followed = bool(candidate.targets - ctx.curated)
    curated = bool(candidate.targets) and not followed
    text = f"{item.title} {item.snippet or ''}"
    if "#shorts" in text.casefold():
        return None
    duration = item.signals.duration_seconds if item.signals else None
    if duration is not None and duration < quality.min_video_seconds:
        return None
    repeat = repeat_penalty(
        ctx.history.get((item.provider, item.external_id)), quality.max_repeat_views
    )
    if repeat is None:
        return None

    views = item.youtube_statistics.view_count if item.youtube_statistics else None
    if (
        not followed
        and quality.min_video_views
        and views is not None
        and views < quality.min_video_views
        and not _new_from_established_channel(item, quality, now)
    ):
        return None

    # A lab blog's descriptions always mention AI, so judge a curated source by its title.
    anchor_text = item.title if curated else text
    off_topic = bool(quality.anchors) and not term_matches(anchor_text, quality.anchors)
    # Titles only: a long description can mention a blocked term in passing.
    blocked = bool(term_matches(item.title, quality.negatives))
    hype = hype_score(item.title, quality.hype_patterns)
    if not followed and (off_topic or blocked or hype >= quality.hype_drop):
        return None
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
    judgment = ctx.judgments.get((item.provider, item.external_id))
    if judgment is not None:
        # The judge read the item. The keyword checks above only guessed.
        # A pitch with real substance stays, and so does release news, which is promotional
        # by nature but is exactly what the What's new lane is for.
        thin_pitch = (
            judgment.vendor_pitch
            and judgment.substance <= 2
            and judgment.format not in ("release", "news")
        )
        unwanted = thin_pitch or judgment.fit <= 1 or judgment.hype >= 4
        weak = judgment.fit < quality.min_discovery_fit or (
            quality.drop_thin_intro and judgment.depth == "intro" and judgment.substance <= 2
        )
        if (unwanted or weak) and not followed:
            return None
        depth = _depth_penalty(judgment.depth, ctx)
        noise = min(1.0, noise + UNWANTED_NOISE * unwanted + depth)
        relevance = judgment.fit / 5
        quality_score = (judgment.fit + judgment.substance) / 10
    affinity = SOURCE_AFFINITY_WEIGHT * ctx.preferences.source(
        item
    ) + TOPIC_AFFINITY_WEIGHT * ctx.preferences.topic(matched)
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
    )


def _raw_engagement(item: ContentItem, now: datetime) -> tuple[float, float, float | None] | None:
    """Per-day rate, total, and like ratio, from points or YouTube stats."""
    signals = item.signals
    points = signals.points if signals and signals.points is not None else None
    if points is None and signals and signals.discussion_points is not None:
        points = signals.discussion_points
    if points is not None:
        return float(points), float(points), None
    stats = item.youtube_statistics
    views = stats.view_count if stats else None
    if stats is None or views is None:
        return None
    # A like ratio from a handful of views says nothing, so it needs some audience.
    ratio = stats.like_count / views if stats.like_count is not None and views >= 1000 else None
    days = max(1.0, (now - item.published_at).total_seconds() / 86_400)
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


def _eligible(entry: _Entry, lane: Lane, now: datetime) -> bool:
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
    return entry.followed or entry.relevance >= lane.min_relevance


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
    lane: Lane, pool: list[_Entry], caps: dict[str, int | None], counts: Counter[str]
) -> list[_Entry]:
    ranked = sorted(
        pool,
        key=lambda entry: (entry.scores[lane.id], entry.candidate.item.published_at),
        reverse=True,
    )
    picked: list[_Entry] = []
    picked_ids: set[int] = set()
    per_target: Counter[str] = Counter()

    def take(entry: _Entry) -> bool:
        provider = entry.candidate.item.provider
        cap = caps.get(provider)
        if cap is not None and counts[provider] >= cap:
            return False
        target = min(entry.candidate.targets, default=None)
        if target is not None and per_target[target] >= lane.max_per_target:
            return False
        picked.append(entry)
        picked_ids.add(id(entry))
        counts[provider] += 1
        if target is not None:
            per_target[target] += 1
        return True

    followed_slots = round(lane.slots * lane.followed_share / 100)
    for followed, quota in ((True, followed_slots), (False, lane.slots - followed_slots)):
        taken = 0
        for entry in ranked:
            if taken >= quota:
                break
            if entry.followed == followed and id(entry) not in picked_ids and take(entry):
                taken += 1
    # A lane with few followed or few discovered candidates borrows from the other side.
    for entry in ranked:
        if len(picked) >= lane.slots:
            break
        if id(entry) not in picked_ids:
            take(entry)
    return sorted(picked, key=lambda entry: entry.scores[lane.id], reverse=True)


POINTS_LABEL = {"hacker_news": "points on Hacker News", "hf_papers": "upvotes on Hugging Face"}
_ARXIV_ID = re.compile(r"\d{4}\.\d{4,5}")


def _paper_id(item: ContentItem) -> str | None:
    if item.provider not in ("arxiv", "hf_papers"):
        return None
    found = _ARXIV_ID.search(item.external_id) or _ARXIV_ID.search(str(item.url))
    return found.group(0) if found else None


def _drop_duplicate_papers(entries: list[_Entry]) -> list[_Entry]:
    """One paper can arrive from arXiv and Hugging Face. Keep the one with upvotes."""
    best: dict[str, _Entry] = {}
    for entry in entries:
        key = _paper_id(entry.candidate.item)
        if key is not None and (key not in best or entry.candidate.item.provider == "hf_papers"):
            best[key] = entry
    return [
        entry
        for entry in entries
        if (key := _paper_id(entry.candidate.item)) is None or best[key] is entry
    ]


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
    if label and item.signals and item.signals.points is not None:
        reasons.append(f"{item.signals.points:,} {label}")
    elif item.signals and item.signals.discussion_points:
        reasons.append(f"Discussed on Hacker News ({item.signals.discussion_points:,} points)")
    if entry.matched:
        reasons.append("Covers " + ", ".join(entry.matched[:2]))
    return reasons


def _scored(
    candidates: list[Candidate], ctx: RankingContext, now: datetime
) -> dict[str, list[_Entry]]:
    """Gate the candidates and score every survivor for each lane it may enter."""
    entries = _drop_duplicate_papers(
        [entry for candidate in candidates if (entry := _prepare(candidate, ctx, now))]
    )
    _apply_engagement(entries, now)
    eligible: dict[str, list[_Entry]] = {}
    for lane in ctx.lanes:
        eligible[lane.id] = [entry for entry in entries if _eligible(entry, lane, now)]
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

    Lanes take turns, so a lane late in the profile is not crowded out by the limit.
    """
    eligible = _scored(candidates, ctx, now)
    ranked = [
        sorted(eligible[lane.id], key=lambda entry: entry.scores[lane.id], reverse=True)[
            : lane.slots * per_lane
        ]
        for lane in ctx.lanes
    ]
    picks: dict[int, Candidate] = {}
    for position in range(max((len(entries) for entries in ranked), default=0)):
        for entries in ranked:
            if position < len(entries) and len(picks) < limit:
                picks.setdefault(id(entries[position].candidate), entries[position].candidate)
    return list(picks.values())


def allocate(
    candidates: list[Candidate],
    ctx: RankingContext,
    now: datetime,
    caps: dict[str, int | None],
) -> list[Candidate]:
    """Gate the candidates, score them per lane, and fill each lane's slots.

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
        chosen[lane.id] = _fill(lane, pool, caps, counts)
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

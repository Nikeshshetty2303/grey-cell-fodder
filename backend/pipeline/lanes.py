from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Self

from ..config.domains import Lane, LaneWeights, QualityConfig
from ..model.content import ContentItem
from ..model.history import SeenInfo
from .quality import hype_score, percentiles, repeat_penalty, term_matches
from .ranking import Candidate, matching_topics

# A video returned by one of the domain's concept searches was already judged relevant by
# the search engine, even when the title shares no words with the concept terms.
SEARCH_PRIOR = 0.25
ANCHOR_MISS_NOISE = 0.4
BLOCKED_TERM_NOISE = 0.6


@dataclass
class RankingContext:
    lanes: list[Lane]
    quality: QualityConfig
    topics: dict[str, list[str]]
    history: dict[tuple[str, str], SeenInfo]
    target_names: dict[str, str]

    @classmethod
    def build(
        cls,
        lanes: list[Lane],
        quality: QualityConfig,
        topics: dict[str, list[str]],
        history: dict[tuple[str, str], SeenInfo],
        target_names: dict[str, str],
        default_slots: int,
    ) -> Self:
        # A domain without lanes still gets a sensible single list.
        return cls(lanes or [fallback_lane(default_slots)], quality, topics, history, target_names)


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
    engagement: float = 0.5
    scores: dict[str, float] = field(default_factory=dict)


def _prepare(candidate: Candidate, ctx: RankingContext) -> _Entry | None:
    """Apply the gates. Returns None when the item should not be shown at all."""
    quality = ctx.quality
    item = candidate.item
    followed = bool(candidate.targets)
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

    off_topic = bool(quality.anchors) and not term_matches(text, quality.anchors)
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
    matched = [topic for topic in ctx.topics if topic in in_title | in_snippet]
    return _Entry(candidate, followed, relevance, matched, noise, repeat)


def _raw_engagement(item: ContentItem, now: datetime) -> float | None:
    if item.signals and item.signals.points is not None:
        return float(item.signals.points)
    views = item.youtube_statistics.view_count if item.youtube_statistics else None
    if views is None:
        return None
    # Views per day, so a week-old hit and a year-old classic are not compared on totals.
    return views / max(1.0, (now - item.published_at).total_seconds() / 86_400)


def _apply_engagement(entries: list[_Entry], now: datetime) -> None:
    """Percentiles are taken within a provider, because points and views are not comparable."""
    by_provider: dict[str, dict[int, float]] = {}
    for index, entry in enumerate(entries):
        raw = _raw_engagement(entry.candidate.item, now)
        if raw is not None:
            by_provider.setdefault(entry.candidate.item.provider, {})[index] = raw
    for raws in by_provider.values():
        for index, percentile in percentiles(raws).items():
            entries[index].engagement = percentile


def _eligible(entry: _Entry, lane: Lane, now: datetime) -> bool:
    item = entry.candidate.item
    # Without a cutoff a lane borrows old leftovers to fill its slots.
    if lane.max_age_days is not None and (now - item.published_at).days > lane.max_age_days:
        return False
    if lane.providers and item.provider not in lane.providers:
        return False
    if lane.content_types and item.content_type not in lane.content_types:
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
        + weights.engagement * entry.engagement
        + weights.cue * cue
        - weights.noise * entry.noise
        - weights.repeat * entry.repeat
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


def _reasons(entry: _Entry, ctx: RankingContext) -> list[str]:
    item = entry.candidate.item
    if entry.followed:
        name = next(
            (
                ctx.target_names[target]
                for target in sorted(entry.candidate.targets)
                if target in ctx.target_names
            ),
            None,
        )
        reasons = [f"You follow {name}" if name else "From a source you follow"]
    else:
        reasons = [f"Discovery · {item.discovery_topic}" if item.discovery_topic else "Discovery"]
    if item.signals and item.signals.points is not None:
        reasons.append(f"{item.signals.points:,} points on Hacker News")
    if entry.matched:
        reasons.append("Covers " + ", ".join(entry.matched[:2]))
    return reasons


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
    entries = [entry for candidate in candidates if (entry := _prepare(candidate, ctx))]
    _apply_engagement(entries, now)
    eligible: dict[str, list[_Entry]] = {}
    for lane in ctx.lanes:
        eligible[lane.id] = [entry for entry in entries if _eligible(entry, lane, now)]
        for entry in eligible[lane.id]:
            entry.scores[lane.id] = _score(entry, lane, now)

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
            entry.candidate.item = entry.candidate.item.model_copy(
                update={"lane": lane.id, "reasons": _reasons(entry, ctx)}
            )
            selected.append(entry.candidate)
    return selected

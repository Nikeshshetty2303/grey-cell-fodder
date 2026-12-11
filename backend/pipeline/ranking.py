import re
from dataclasses import dataclass, field
from datetime import datetime

from ..model.content import ContentItem


def matching_topics(text: str, topics: dict[str, list[str]]) -> set[str]:
    normalized = " ".join(re.findall(r"[^\W_]+", text.casefold()))
    words = f" {normalized} "
    return {
        topic
        for topic, terms in topics.items()
        if any(f" {term.casefold()} " in words for term in terms)
    }


@dataclass
class Candidate:
    item: ContentItem
    identities: set[tuple[str, str]]
    targets: set[str] = field(default_factory=set)
    discovery_topic: str | None = None
    score: float = 0.0
    discovery_position: int | None = None


def select_provider_items(
    usual: list[tuple[str, list[ContentItem]]],
    discoveries: list[tuple[ContentItem, str]],
    topics: dict[str, list[str]],
    now: datetime,
    limit: int | None,
    *,
    preserve_discovery_order: bool = False,
) -> tuple[list[Candidate], tuple[int, int]]:
    candidates: list[Candidate] = []

    def add(item: ContentItem, target: str | None, topic: str | None = None) -> None:
        url = str(item.url).split("#", 1)[0]
        if item.provider == "substack":
            url = url.split("?", 1)[0].rstrip("/")
        identities = {("id", item.external_id), ("url", url)}
        matches = [candidate for candidate in candidates if candidate.identities & identities]
        if matches:
            candidate = matches[0]
            candidate.identities.update(identities)
            for duplicate in matches[1:]:
                candidate.targets.update(duplicate.targets)
                candidate.identities.update(duplicate.identities)
                candidates.remove(duplicate)
        else:
            candidate = Candidate(item, identities, discovery_topic=topic)
            candidates.append(candidate)
        if target is not None:
            candidate.targets.add(target)

    for target, items in usual:
        for item in items:
            add(item, target)
    for item, topic in discoveries:
        add(item, None, topic)

    for position, candidate in enumerate(candidates):
        if preserve_discovery_order and not candidate.targets:
            candidate.discovery_position = position
        item = candidate.item
        title_matches = matching_topics(item.title, topics)
        snippet_matches = matching_topics(item.snippet or "", topics)
        if not candidate.targets and candidate.discovery_topic is not None:
            matches = title_matches or snippet_matches
            topic = next((topic for topic in topics if topic in matches), candidate.discovery_topic)
            candidate.item = item.model_copy(update={"discovery_topic": topic})

        age_days = max(0, (now - item.published_at).total_seconds()) / 86_400
        half_life = 1 if item.provider == "hacker_news" else 3
        recency = 2 ** (-age_days / half_life)
        relevance = min(1.0, 0.5 * len(title_matches) + 0.25 * len(snippet_matches - title_matches))
        candidate.score = recency + relevance

    candidates.sort(key=rank_key, reverse=True)
    total_targets = len({target for target, items in usual if items})
    if limit is None or len(candidates) <= limit:
        return candidates, (total_targets, total_targets)

    uncovered = {target for target, items in usual if items}
    selected: set[int] = set()
    # Reserve slots for coverage first, breaking ties in favor of the higher ranked item.
    while uncovered and len(selected) < limit:
        best = max(
            range(len(candidates)), key=lambda index: len(candidates[index].targets & uncovered)
        )
        selected.add(best)
        uncovered.difference_update(candidates[best].targets)

    remaining = [index for index in range(len(candidates)) if index not in selected]
    selected.update(remaining[: limit - len(selected)])
    return (
        [candidate for index, candidate in enumerate(candidates) if index in selected],
        (total_targets - len(uncovered), total_targets),
    )


def rank_key(candidate: Candidate) -> tuple[float, datetime]:
    return candidate.score, candidate.item.published_at

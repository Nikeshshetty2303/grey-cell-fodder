import re
from dataclasses import dataclass, field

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
    discovery_position: int | None = None


def merge_candidates(
    usual: list[tuple[str, list[ContentItem]]],
    discoveries: list[tuple[ContentItem, str]],
    topics: dict[str, list[str]],
    *,
    preserve_discovery_order: bool = False,
) -> list[Candidate]:
    """Combine a provider's saved-target items and discoveries into one list without cutting it.

    An item found twice, by ID or by URL, becomes one candidate that keeps every target that
    returned it. Ranking and slot limits belong to the lane stage, which sees engagement.
    """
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
        if not candidate.targets and candidate.discovery_topic is not None:
            item = candidate.item
            matches = matching_topics(item.title, topics) or matching_topics(
                item.snippet or "", topics
            )
            topic = next((topic for topic in topics if topic in matches), candidate.discovery_topic)
            candidate.item = item.model_copy(update={"discovery_topic": topic})
    return candidates

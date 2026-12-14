"""What the reader's ratings, saves, and opens say about sources, topics, and depth.

Worked out from the stored history on every run, so there is no learned state to keep in step.
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from ..model.content import ContentItem
from ..model.history import Reaction, ReactionKind
from .ranking import matching_topics

# Neutral observations every source and topic starts with, so one rating moves a score a little.
PRIOR = 3.0
# How much each reaction says about the item's source and about its topics.
SOURCE_SIGNAL: dict[ReactionKind, float] = {
    "up": 1.0,
    "save": 1.0,
    "open": 0.25,
    "down": -1.0,
    "clickbait": -1.0,
    "slop": -1.0,
    "off_topic": -1.0,
}
TOPIC_SIGNAL: dict[ReactionKind, float] = {
    "up": 1.0,
    "save": 1.0,
    "open": 0.25,
    "off_topic": -1.0,
}


@dataclass(frozen=True)
class Preferences:
    """Affinities run from -1 (always rejected) to 1 (always liked)."""

    sources: dict[str, float] = field(default_factory=dict)
    topics: dict[str, float] = field(default_factory=dict)
    # Positive when items are skipped as too basic, negative when skipped as too advanced.
    depth_lean: float = 0.0

    def source(self, item: ContentItem) -> float:
        key = source_key(item)
        return self.sources.get(key, 0.0) if key else 0.0

    def topic(self, matched: list[str]) -> float:
        if not matched:
            return 0.0
        return sum(self.topics.get(name, 0.0) for name in matched) / len(matched)


def source_key(item: ContentItem) -> str | None:
    """Who published the item, or None when that says nothing about its quality."""
    if item.provider == "youtube":
        return f"youtube:{item.channel.casefold()}" if item.channel else None
    # A paper host such as arXiv publishes everything, good or bad.
    if item.content_type == "paper":
        return None
    url = urlsplit(str(item.url))
    host = (url.hostname or "").removeprefix("www.")
    if host == "github.com":
        return "/".join([host, *url.path.strip("/").split("/")[:2]]).casefold()
    # A Hacker News thread with no article behind it has no publisher.
    return None if host == "news.ycombinator.com" else host or None


def _affinity(totals: dict[str, float], weights: dict[str, float]) -> dict[str, float]:
    return {key: totals[key] / (weight + PRIOR) for key, weight in weights.items()}


def learn_preferences(reactions: Iterable[Reaction], topics: dict[str, list[str]]) -> Preferences:
    sources: defaultdict[str, float] = defaultdict(float)
    source_weights: defaultdict[str, float] = defaultdict(float)
    by_topic: defaultdict[str, float] = defaultdict(float)
    topic_weights: defaultdict[str, float] = defaultdict(float)
    depth: defaultdict[str, int] = defaultdict(int)
    for reaction in reactions:
        item, kind = reaction.item, reaction.kind
        if kind in ("too_basic", "too_advanced"):
            depth[kind] += 1
        key = source_key(item)
        if key and (value := SOURCE_SIGNAL.get(kind)):
            sources[key] += value
            source_weights[key] += abs(value)
        if value := TOPIC_SIGNAL.get(kind):
            for name in matching_topics(f"{item.title} {item.snippet or ''}", topics):
                by_topic[name] += value
                topic_weights[name] += abs(value)
    basic, advanced = depth["too_basic"], depth["too_advanced"]
    return Preferences(
        _affinity(sources, source_weights),
        _affinity(by_topic, topic_weights),
        (basic - advanced) / (basic + advanced + PRIOR),
    )


# A source or topic is worth naming once at least one clear signal points its way.
NOTABLE = 0.25
MAX_NAMED = 5


def _display(key: str) -> str:
    return f"{key.removeprefix('youtube:')} (YouTube)" if key.startswith("youtube:") else key


def _named(scores: dict[str, float], liked: bool) -> str:
    chosen = sorted(
        (value, key)
        for key, value in scores.items()
        if (value >= NOTABLE if liked else value <= -NOTABLE)
    )
    if liked:
        chosen.reverse()
    return ", ".join(_display(key) for _, key in chosen[:MAX_NAMED])


def describe_preferences(preferences: Preferences) -> str:
    """The learned scores in plain lines, so the judge reads a pattern instead of guessing one."""
    lines = []
    for label, scores, liked in (
        ("Sources you favour", preferences.sources, True),
        ("Sources you skip", preferences.sources, False),
        ("Topics you engage with", preferences.topics, True),
        ("Topics you mark off-topic", preferences.topics, False),
    ):
        if named := _named(scores, liked):
            lines.append(f"- {label}: {named}")
    if preferences.depth_lean >= NOTABLE:
        lines.append("- You find intro material too basic.")
    elif preferences.depth_lean <= -NOTABLE:
        lines.append("- You find advanced material too advanced.")
    return "\n".join(lines)

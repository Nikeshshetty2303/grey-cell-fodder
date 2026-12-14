import json
import re
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..model.judgment import Format
from ..model.sources import ContentType, Provider, YouTubeSearchOrder

DEFAULT_DOMAIN = "ai-engineering"
DOMAINS_PATH = Path(__file__).with_suffix(".json")


ConceptName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
SearchPhrase = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class Topic(BaseModel):
    """One interest of the reader, used by every source that searches and every keyword check."""

    name: ConceptName
    description: str = Field(default="", max_length=160)  # one line, shown in the persona
    # Natural-language searches for YouTube. A topic with none is not searched there.
    phrases: list[SearchPhrase] = Field(default_factory=list, max_length=8)
    # Short related words: Hacker News and arXiv searches, and the keyword relevance check.
    terms: list[SearchPhrase] = Field(default_factory=list, max_length=20)
    enabled: bool = True
    search_order: YouTubeSearchOrder = "relevance"
    # Replaces the arXiv query derived from the name and terms, for readers who know the syntax.
    arxiv_query: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = (
        None
    )


def _unique_topics(topics: list[Topic]) -> list[Topic]:
    if len({topic.name.casefold() for topic in topics}) != len(topics):
        raise ValueError("Topic names must be unique.")
    return topics


Topics = Annotated[list[Topic], Field(max_length=20), AfterValidator(_unique_topics)]


class DiscoveryQuery(BaseModel):
    topic: str  # what a discovered item is labelled with when no topic matches its title
    query: str


class DiscoveryConfig(BaseModel):
    """What Discover searches for and which words count as relevant. Derived from topics."""

    topics: dict[str, list[str]] = Field(default_factory=dict)
    queries: dict[Literal["hacker_news", "arxiv", "youtube", "substack"], list[DiscoveryQuery]] = (
        Field(default_factory=dict)
    )


def _search_texts(topic: Topic) -> list[str]:
    """The name and the first related term: short enough for keyword search engines."""
    seen: set[str] = set()
    texts = []
    for text in [topic.name, *topic.terms[:1]]:
        key = " ".join(text.casefold().split())
        if key not in seen:
            seen.add(key)
            texts.append(text)
    return texts


def _arxiv_query(topics: list[Topic], categories: list[str]) -> str | None:
    clauses: list[str] = []
    for topic in topics:
        if topic.arxiv_query:
            clauses.append(f"({topic.arxiv_query})")
        else:
            clauses.extend(f'abs:"{text.replace(chr(34), "")}"' for text in _search_texts(topic))
    clauses = list(dict.fromkeys(clauses))
    if not clauses:
        return None
    scope = " OR ".join(f"cat:{category}" for category in categories)
    return f"({scope}) AND ({' OR '.join(clauses)})" if scope else " OR ".join(clauses)


def _joined(names: list[str]) -> str:
    if len(names) < 3:
        return " and ".join(names)
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def build_discovery(
    domain_name: str, topics: list[Topic], categories: list[str] | None = None
) -> DiscoveryConfig:
    """One list of topics becomes every provider's searches and the keyword vocabulary."""
    active = [topic for topic in topics if topic.enabled]
    if not active:
        return DiscoveryConfig()
    queries: dict[str, list[DiscoveryQuery]] = {
        "hacker_news": [
            DiscoveryQuery(topic=topic.name, query=text)
            for topic in active
            for text in _search_texts(topic)
        ],
        # One search a run, so it carries the first few topics together.
        "substack": [
            DiscoveryQuery(topic=domain_name, query=_joined([topic.name for topic in active[:3]]))
        ],
    }
    if arxiv := _arxiv_query(active, categories or []):
        queries["arxiv"] = [DiscoveryQuery(topic=domain_name, query=arxiv)]
    return DiscoveryConfig(
        topics={topic.name: [topic.name, *topic.terms] for topic in active},
        queries=queries,  # type: ignore[arg-type]
    )


LaneId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class LaneWeights(BaseModel):
    """How much each feature counts toward a lane score. Every feature is scaled 0 to 1."""

    relevance: float = Field(default=0.0, ge=0, le=3)
    freshness: float = Field(default=0.0, ge=0, le=3)
    trust: float = Field(default=0.0, ge=0, le=3)  # the reader follows the source
    engagement: float = Field(default=0.0, ge=0, le=3)  # percentile among the run's candidates
    quality: float = Field(default=0.0, ge=0, le=3)  # the judge's fit and substance
    cue: float = Field(default=0.0, ge=0, le=3)  # title or snippet matches the lane's cue words
    noise: float = Field(default=1.0, ge=0, le=3)  # subtracted: hype, off-topic, or blocked terms
    repeat: float = Field(
        default=1.0, ge=0, le=3
    )  # subtracted: shown in earlier runs, never opened


class Lane(BaseModel):
    """One reading intent in a domain: its own sources, freshness, scoring, and size.

    `slots` is the most the lane shows at a feed size of about 20, and grows with the size.
    Items over the quality bar fill it; below the bar, items only top the lane up to
    `min_slots`.
    """

    id: LaneId
    name: ConceptName
    description: str = Field(default="", max_length=160)  # one line: what this lane is for
    slots: int = Field(gt=0, le=50)
    min_slots: int = Field(default=2, ge=0, le=50)
    providers: list[Provider] = Field(default_factory=list)  # empty means any provider
    content_types: list[ContentType] = Field(default_factory=list)  # empty means any type
    # Judged formats that belong in another lane. Unjudged items are not affected.
    exclude_formats: list[Format] = Field(default_factory=list)
    half_life_days: float = Field(default=7.0, gt=0)
    max_age_days: float | None = Field(default=None, gt=0)  # older items are never eligible
    # rate: views or points per day, for news. total: views and like ratio, for evergreen items.
    engagement_basis: Literal["rate", "total"] = "rate"
    # Keeps one followed author from filling a lane. Grows with the feed size.
    max_per_target: int = Field(default=2, gt=0)
    min_relevance: float = Field(default=0.0, ge=0, le=1)  # applies to discoveries only
    cues: list[Term] = Field(default_factory=list, max_length=40)
    weights: LaneWeights = Field(default_factory=LaneWeights)


class QualityConfig(BaseModel):
    """Domain-wide gates. Discoveries that fail are dropped; followed items are penalised."""

    anchors: list[Term] = Field(default_factory=list, max_length=200)  # at least one must match
    negatives: list[Term] = Field(default_factory=list, max_length=100)  # matched in titles only
    hype_patterns: list[str] = Field(default_factory=list, max_length=40)  # case-insensitive regex
    hype_drop: float = Field(default=0.5, gt=0, le=1)  # each matching pattern adds 0.35
    min_hn_points: int = Field(default=0, ge=0)
    # When enabled, every YouTube candidate needs a verified count at or above this floor.
    min_video_views: int = Field(default=0, ge=0)
    # Discoveries the judge rates below this fit are dropped. Followed ones only rank lower.
    min_discovery_fit: int = Field(default=2, ge=0, le=5)
    # Drop discovered items the judge calls intro level with little substance.
    drop_thin_intro: bool = False
    min_video_seconds: int = Field(
        default=0, ge=0
    )  # drops Shorts and clips when the duration is known
    # Added to noise when the judge rates an item at this depth, e.g. {"intro": 0.4}.
    depth_penalty: dict[str, float] = Field(default_factory=dict)
    max_repeat_views: int = Field(default=3, gt=0)  # unopened items go after this many days shown
    # The quality bar: the judge's fit an item needs to be shown beyond a lane's minimum.
    bar_fit: int = Field(default=3, ge=0, le=5)
    bar_fit_followed: int = Field(default=2, ge=0, le=5)

    @field_validator("hype_patterns")
    @classmethod
    def compilable(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            re.compile(pattern)
        return patterns


class DomainProfile(BaseModel):
    name: str
    targets: dict[Provider, list[str]]
    # The reader's interests. Saved topics replace this list, as saved concepts used to.
    topics: Topics = Field(default_factory=list)
    arxiv_categories: list[str] = Field(default_factory=lambda: ["cs.AI", "cs.CL", "cs.LG"])
    discovery: DiscoveryConfig = Field(default_factory=DiscoveryConfig)  # derived from topics
    quality: QualityConfig = Field(default_factory=QualityConfig)
    # The reader's stated preferences. Seeds the "What I want" section of the persona file.
    persona: str = ""
    lanes: list[Lane] = Field(default_factory=list)

    @model_validator(mode="after")
    def derive_discovery(self) -> Self:
        """The searches the default topics produce. A reader's own topics are derived per run.

        Skipped when a profile arrives with its discovery already set, as when the API checks a
        response, so that edits made to the response are not undone.
        """
        if "discovery" not in self.model_fields_set:
            self.discovery = build_discovery(self.name, self.topics, self.arxiv_categories)
        return self

    @field_validator("lanes")
    @classmethod
    def unique_lanes(cls, lanes: list[Lane]) -> list[Lane]:
        if len({lane.id for lane in lanes}) != len(lanes):
            raise ValueError("Lane IDs must be unique.")
        return lanes


def load_domains() -> dict[str, DomainProfile]:
    data = json.loads(DOMAINS_PATH.read_text(encoding="utf-8"))
    return {key: DomainProfile.model_validate(profile) for key, profile in data.items()}

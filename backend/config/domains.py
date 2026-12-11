import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator

from ..model.sources import ContentType, Provider, YouTubeSearchOrder

DEFAULT_DOMAIN = "ai-engineering"
DOMAINS_PATH = Path(__file__).with_suffix(".json")


ConceptName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
SearchPhrase = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class YouTubeConcept(BaseModel):
    name: ConceptName
    phrases: list[SearchPhrase] = Field(min_length=1, max_length=8)
    terms: list[SearchPhrase] = Field(default_factory=list, max_length=20)
    enabled: bool = True
    search_order: YouTubeSearchOrder = "relevance"


def _unique_concepts(concepts: list[YouTubeConcept]) -> list[YouTubeConcept]:
    if len({concept.name.casefold() for concept in concepts}) != len(concepts):
        raise ValueError("Concept names must be unique.")
    return concepts


YouTubeConcepts = Annotated[
    list[YouTubeConcept], Field(max_length=20), AfterValidator(_unique_concepts)
]


class DiscoveryConfig(BaseModel):
    topics: dict[str, list[str]] = Field(default_factory=dict)
    queries: dict[Literal["hacker_news", "arxiv", "youtube", "substack"], dict[str, str]] = Field(
        default_factory=dict
    )


LaneId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,30}$")]
Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class LaneWeights(BaseModel):
    """How much each feature counts toward a lane score. Every feature is scaled 0 to 1."""

    relevance: float = Field(default=0.0, ge=0, le=3)
    freshness: float = Field(default=0.0, ge=0, le=3)
    trust: float = Field(default=0.0, ge=0, le=3)  # the reader follows the source
    engagement: float = Field(default=0.0, ge=0, le=3)  # percentile among the run's candidates
    cue: float = Field(default=0.0, ge=0, le=3)  # title or snippet matches the lane's cue words
    noise: float = Field(default=1.0, ge=0, le=3)  # subtracted: hype, off-topic, or blocked terms
    repeat: float = Field(
        default=1.0, ge=0, le=3
    )  # subtracted: shown in earlier runs, never opened


class Lane(BaseModel):
    """One reading intent in a domain: its own sources, freshness, scoring, and slot count."""

    id: LaneId
    name: ConceptName
    description: str = Field(default="", max_length=160)  # one line: what this lane is for
    slots: int = Field(gt=0, le=50)
    providers: list[Provider] = Field(default_factory=list)  # empty means any provider
    content_types: list[ContentType] = Field(default_factory=list)  # empty means any type
    half_life_days: float = Field(default=7.0, gt=0)
    max_age_days: float | None = Field(default=None, gt=0)  # older items are never eligible
    followed_share: int = Field(default=50, ge=0, le=100)  # percent of slots for followed sources
    # rate: views or points per day, for news. total: views and like ratio, for evergreen items.
    engagement_basis: Literal["rate", "total"] = "rate"
    max_per_target: int = Field(default=2, gt=0)  # keeps one followed author from filling a lane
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
    # Discoveries older than a day with fewer views than this are dropped. Followed ones stay.
    min_video_views: int = Field(default=0, ge=0)
    min_video_seconds: int = Field(
        default=0, ge=0
    )  # drops Shorts and clips when the duration is known
    max_repeat_views: int = Field(default=3, gt=0)  # unopened items disappear after this many runs

    @field_validator("hype_patterns")
    @classmethod
    def compilable(cls, patterns: list[str]) -> list[str]:
        for pattern in patterns:
            re.compile(pattern)
        return patterns


class DomainProfile(BaseModel):
    name: str
    targets: dict[Provider, list[str]]
    discovery: DiscoveryConfig = Field(default_factory=DiscoveryConfig)
    youtube_concepts: YouTubeConcepts = Field(default_factory=list)
    quality: QualityConfig = Field(default_factory=QualityConfig)
    lanes: list[Lane] = Field(default_factory=list)

    @field_validator("lanes")
    @classmethod
    def unique_lanes(cls, lanes: list[Lane]) -> list[Lane]:
        if len({lane.id for lane in lanes}) != len(lanes):
            raise ValueError("Lane IDs must be unique.")
        return lanes


def load_domains() -> dict[str, DomainProfile]:
    data = json.loads(DOMAINS_PATH.read_text(encoding="utf-8"))
    return {key: DomainProfile.model_validate(profile) for key, profile in data.items()}

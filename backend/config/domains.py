import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from ..model.sources import Provider, YouTubeSearchOrder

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


class DomainProfile(BaseModel):
    name: str
    targets: dict[Provider, list[str]]
    discovery: DiscoveryConfig = Field(default_factory=DiscoveryConfig)
    youtube_concepts: YouTubeConcepts = Field(default_factory=list)


def load_domains() -> dict[str, DomainProfile]:
    data = json.loads(DOMAINS_PATH.read_text(encoding="utf-8"))
    return {key: DomainProfile.model_validate(profile) for key, profile in data.items()}

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ..model.sources import Provider

DEFAULT_DOMAIN = "ai-engineering"
DOMAINS_PATH = Path(__file__).with_suffix(".json")


class DiscoveryConfig(BaseModel):
    topics: dict[str, list[str]] = Field(default_factory=dict)
    queries: dict[Literal["hacker_news", "arxiv", "youtube", "substack"], dict[str, str]] = Field(
        default_factory=dict
    )


class DomainProfile(BaseModel):
    name: str
    targets: dict[Provider, list[str]]
    discovery: DiscoveryConfig = Field(default_factory=DiscoveryConfig)


def load_domains() -> dict[str, DomainProfile]:
    data = json.loads(DOMAINS_PATH.read_text(encoding="utf-8"))
    return {key: DomainProfile.model_validate(profile) for key, profile in data.items()}

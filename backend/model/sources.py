from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, PositiveInt

USER_TARGET_PREFIX = "user:"

Provider = Literal["youtube", "substack", "arxiv", "reddit", "x", "github", "hacker_news"]
ContentType = Literal["video", "article", "paper", "post", "repository"]
TargetKind = Literal["channel", "feed", "search", "account", "community"]
YouTubeSearchOrder = Literal["relevance", "viewCount"]


class SourceTarget(BaseModel):
    id: str
    name: str
    kind: TargetKind
    target: str  # Channel handle, feed URL, or search query
    fetch_limit: PositiveInt = 10
    enabled: bool = True
    youtube_search_order: YouTubeSearchOrder = "relevance"
    min_points: NonNegativeInt = 0  # Hacker News only: skip stories below this score


class Source(BaseModel):
    name: Provider
    default_content_type: ContentType
    display_limit: PositiveInt | None = None
    enabled: bool = True
    targets: list[SourceTarget] = Field(default_factory=list)

from typing import Literal

from pydantic import BaseModel, Field, NonNegativeInt, PositiveInt

USER_TARGET_PREFIX = "user:"

Provider = Literal[
    "youtube", "substack", "arxiv", "reddit", "x", "github", "hacker_news", "hf_papers", "blogs"
]
ContentType = Literal["video", "article", "paper", "post", "repository"]
TargetKind = Literal["channel", "feed", "search", "account", "community"]
YouTubeSearchOrder = Literal["relevance", "viewCount"]
# How much the reader wants from a source. A score adjustment, never a hard cap.
SourceWeight = Literal["more", "normal", "less"]
# About how many items a run shows. Lane maximums scale with it.
FeedSize = Literal[20, 40, 60]


class SourceTarget(BaseModel):
    id: str
    name: str
    kind: TargetKind
    target: str  # Channel handle, feed URL, or search query
    fetch_limit: PositiveInt = 10
    enabled: bool = True
    youtube_search_order: YouTubeSearchOrder = "relevance"
    min_points: NonNegativeInt = 0  # Hacker News only: skip stories below this score
    # A pre-vetted pool, not a person the reader follows. Items face the discovery gates but
    # get a small relevance prior, and the feed says where they came from.
    curated: bool = False


class Source(BaseModel):
    name: Provider
    default_content_type: ContentType
    weight: SourceWeight = "normal"
    enabled: bool = True
    targets: list[SourceTarget] = Field(default_factory=list)

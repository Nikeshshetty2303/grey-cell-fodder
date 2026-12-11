from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, NonNegativeInt

from .sources import ContentType, Provider


class YouTubeStatistics(BaseModel):
    view_count: NonNegativeInt | None = None
    like_count: NonNegativeInt | None = None
    comment_count: NonNegativeInt | None = None


class VideoDetails(BaseModel):
    statistics: YouTubeStatistics | None = None
    duration_seconds: NonNegativeInt | None = None


class ItemSignals(BaseModel):
    """Ranking inputs captured at fetch time. They are live only and never archived."""

    points: NonNegativeInt | None = None
    comments: NonNegativeInt | None = None
    duration_seconds: NonNegativeInt | None = None


class ContentItem(BaseModel):
    provider: Provider
    external_id: str
    content_type: ContentType
    title: str
    url: HttpUrl
    published_at: AwareDatetime
    cover_url: HttpUrl | None = None
    snippet: str | None = None
    discovery_topic: str | None = None
    youtube_statistics: YouTubeStatistics | None = None
    signals: ItemSignals | None = None
    # Per-run ranking output. The run archive stores these beside the item, not in its version.
    lane: str | None = None
    reasons: list[str] = Field(default_factory=list)

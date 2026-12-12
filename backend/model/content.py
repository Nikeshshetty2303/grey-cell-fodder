from pydantic import AwareDatetime, BaseModel, Field, HttpUrl, NonNegativeInt

from .judgment import Judgment
from .sources import ContentType, Provider


class YouTubeStatistics(BaseModel):
    view_count: NonNegativeInt | None = None
    like_count: NonNegativeInt | None = None
    comment_count: NonNegativeInt | None = None


class VideoDetails(BaseModel):
    statistics: YouTubeStatistics | None = None
    duration_seconds: NonNegativeInt | None = None
    channel_id: str | None = None
    channel_title: str | None = None


class ItemSignals(BaseModel):
    """Ranking inputs captured at fetch time. They are live only and never archived."""

    points: NonNegativeInt | None = None
    comments: NonNegativeInt | None = None
    duration_seconds: NonNegativeInt | None = None
    author: str | None = None  # channel or writer, when the source names one
    subscribers: NonNegativeInt | None = None
    # A Hacker News thread about this article: social proof for sources with no engagement.
    discussion_points: NonNegativeInt | None = None
    discussion_comments: NonNegativeInt | None = None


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
    channel: str | None = None  # kept in the archive, so ratings can follow a channel
    youtube_statistics: YouTubeStatistics | None = None
    signals: ItemSignals | None = None
    # Full text from the feed, for the judge only. Live only, never archived.
    body: str | None = None
    # Per-run ranking output. The run archive stores these beside the item, not in its version.
    lane: str | None = None
    reasons: list[str] = Field(default_factory=list)
    judgment: Judgment | None = None

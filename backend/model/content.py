from pydantic import AwareDatetime, BaseModel, HttpUrl, NonNegativeInt

from .sources import ContentType, Provider


class YouTubeStatistics(BaseModel):
    view_count: NonNegativeInt | None = None
    like_count: NonNegativeInt | None = None
    comment_count: NonNegativeInt | None = None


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

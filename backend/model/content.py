from pydantic import AwareDatetime, BaseModel, HttpUrl

from .sources import ContentType, Provider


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

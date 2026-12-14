import asyncio
import os
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser

import httpx
from pydantic import BaseModel, Field, HttpUrl, ValidationError

from ..model.content import ContentItem
from ._covers import cover_url
from .substack import HOSTED_PUBLICATION

SEARCH_URL = "https://api.tavily.com/search"
USAGE_URL = "https://api.tavily.com/usage"
SEARCH_RESULTS = 12
POST_PATH = re.compile(r"/p/[a-zA-Z0-9_-]{1,200}/?")
POST_WINDOW = timedelta(days=30)


def tavily_search_enabled() -> bool:
    return os.getenv("TAVILY_SEARCH_ENABLED", "").strip().lower() in {"true", "1", "yes", "on"}


def tavily_api_key() -> str | None:
    return os.getenv("TAVILY_API_KEY", "").strip() or None


async def fetch_usage(api_key: str, client: httpx.AsyncClient) -> dict[str, object] | None:
    """Plan and key usage. Reading it costs no credits."""
    try:
        response = await client.get(USAGE_URL, headers={"Authorization": f"Bearer {api_key}"})
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError):
        return None
    return data if isinstance(data, dict) else None


class SearchResult(BaseModel):
    title: str
    url: str
    content: str = ""
    published_date: str | None = None


class SearchResponse(BaseModel):
    results: list[object] = Field(default_factory=list)


class _PostMetadata(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.published: str | None = None
        self.image: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            meta = dict(attrs)
            if meta.get("property") == "article:published_time" or meta.get("itemprop") == (
                "datePublished"
            ):
                self.published = meta.get("content") or self.published
            elif meta.get("property") == "og:image":
                self.image = meta.get("content") or self.image


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
        except (TypeError, ValueError, OverflowError):
            return None
    return date.astimezone(UTC) if date.tzinfo else date.replace(tzinfo=UTC)


def _post_url(value: str) -> httpx.URL | None:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        return None
    if (
        url.scheme != "https"
        or url.userinfo
        or url.port is not None
        or not HOSTED_PUBLICATION.fullmatch(url.host)
        or not POST_PATH.fullmatch(url.path)
    ):
        return None
    return url.copy_with(path=url.path.rstrip("/"), query=None, fragment=None)


async def _post_metadata(
    url: httpx.URL, client: httpx.AsyncClient
) -> tuple[datetime | None, HttpUrl | None]:
    try:
        async with client.stream("GET", url, follow_redirects=False, timeout=5.0) as response:
            response.raise_for_status()
            metadata = _PostMetadata()
            characters = 0
            async for chunk in response.aiter_text(chunk_size=8192):
                metadata.feed(chunk)
                characters += len(chunk)
                if metadata.published or characters >= 131_072:
                    break
            return _parse_date(metadata.published), cover_url(metadata.image, str(url))
    except httpx.HTTPError:
        return None, None


async def search_substack(
    query: str, client: httpx.AsyncClient, api_key: str, now: datetime
) -> list[ContentItem]:
    response = await client.post(
        SEARCH_URL,
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "query": query,
            "search_depth": "basic",
            "max_results": SEARCH_RESULTS,
            "time_range": "month",
            "include_domains": ["substack.com"],
            "include_published_date": True,
            "include_answer": False,
            "include_raw_content": False,
        },
        follow_redirects=False,
    )
    response.raise_for_status()
    results = SearchResponse.model_validate_json(response.content).results
    posts: dict[httpx.URL, SearchResult] = {}
    for record in results[:SEARCH_RESULTS]:
        try:
            result = SearchResult.model_validate(record)
        except ValidationError:
            continue
        url = _post_url(result.url)
        if url is not None and result.title.strip():
            posts.setdefault(url, result)

    async def normalize(url: httpx.URL, result: SearchResult) -> ContentItem | None:
        published, image = await _post_metadata(url, client)
        published = published or _parse_date(result.published_date)
        if published is None or not now - POST_WINDOW <= published <= now:
            return None
        return ContentItem.model_validate(
            {
                "provider": "substack",
                "external_id": str(url),
                "content_type": "article",
                "title": unescape(result.title.strip()),
                "url": str(url),
                "published_at": published,
                "cover_url": image,
                "snippet": result.content or None,
            }
        )

    items = await asyncio.gather(*(normalize(url, result) for url, result in posts.items()))
    return [item for item in items if item is not None]

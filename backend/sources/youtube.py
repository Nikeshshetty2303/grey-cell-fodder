from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any

import httpx
from pydantic import HttpUrl

from ..model.content import ContentItem
from ..model.sources import SourceTarget

API_URL = "https://www.googleapis.com/youtube/v3"


def _video_item(video_id: str, published_at: str, snippet: dict[str, Any]) -> ContentItem:
    return ContentItem(
        provider="youtube",
        external_id=video_id,
        content_type="video",
        title=unescape(snippet["title"]),
        url=HttpUrl(f"https://www.youtube.com/watch?v={video_id}"),
        published_at=datetime.fromisoformat(published_at),
        cover_url=snippet.get("thumbnails", {}).get("high", {}).get("url"),
        snippet=snippet.get("description"),
    )


async def _search_youtube(
    target: SourceTarget, client: httpx.AsyncClient, api_key: str
) -> list[ContentItem]:
    since = datetime.now(UTC) - timedelta(days=30)
    response = await client.get(
        f"{API_URL}/search",
        params={
            "part": "snippet",
            "type": "video",
            "q": target.target,
            "publishedAfter": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "order": "relevance",
            "maxResults": min(target.fetch_limit, 50),
            "key": api_key,
        },
    )
    response.raise_for_status()
    return [
        _video_item(entry["id"]["videoId"], entry["snippet"]["publishedAt"], entry["snippet"])
        for entry in response.json()["items"]
        if entry.get("id", {}).get("videoId") and entry.get("snippet", {}).get("publishedAt")
    ]


async def fetch_youtube(
    target: SourceTarget, client: httpx.AsyncClient, api_key: str
) -> list[ContentItem]:
    if target.kind == "search":
        return await _search_youtube(target, client, api_key)

    response = await client.get(
        f"{API_URL}/channels",
        params={
            "part": "contentDetails",
            "forHandle": target.target,
            "key": api_key,
        },
    )
    response.raise_for_status()
    channels = response.json()["items"]
    if not channels:
        raise ValueError(f"Channel not found: {target.target}")

    uploads = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    response = await client.get(
        f"{API_URL}/playlistItems",
        params={
            "part": "snippet,contentDetails",
            "playlistId": uploads,
            "maxResults": min(target.fetch_limit, 50),
            "key": api_key,
        },
    )
    response.raise_for_status()

    videos = []
    for entry in response.json()["items"]:
        details = entry["contentDetails"]
        if not details.get("videoPublishedAt"):
            continue

        videos.append(
            _video_item(details["videoId"], details["videoPublishedAt"], entry["snippet"])
        )

    return sorted(videos, key=lambda video: video.published_at, reverse=True)

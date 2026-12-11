import logging
import re
from datetime import UTC, datetime, timedelta
from html import unescape
from typing import Any

import httpx
from pydantic import HttpUrl, ValidationError
from youtube_transcript_api import YouTubeTranscriptApi

from ..model.content import ContentItem, VideoDetails, YouTubeStatistics
from ..model.sources import SourceTarget

API_URL = "https://www.googleapis.com/youtube/v3"
DAILY_QUOTA = 10_000  # units per project per Pacific day, unless Google raised it
logger = logging.getLogger(__name__)
_DURATION = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


def parse_duration(value: object) -> int | None:
    """Seconds in an ISO 8601 video duration. Live streams report P0D and return None."""
    match = _DURATION.fullmatch(value) if isinstance(value, str) else None
    if match is None or not any(match.groups()):
        return None
    hours, minutes, seconds = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds


async def fetch_youtube_details(
    video_ids: list[str], client: httpx.AsyncClient, api_key: str
) -> dict[str, VideoDetails]:
    details: dict[str, VideoDetails] = {}
    for offset in range(0, len(video_ids), 50):
        try:
            response = await client.get(
                f"{API_URL}/videos",
                params={
                    "part": "snippet,statistics,contentDetails",
                    "id": ",".join(video_ids[offset : offset + 50]),
                    "key": api_key,
                },
            )
            response.raise_for_status()
            entries = response.json()["items"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Could not retrieve a batch of YouTube video details.")
            continue

        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                continue
            counts = entry.get("statistics")
            content = entry.get("contentDetails")
            raw_snippet = entry.get("snippet")
            snippet: dict[str, Any] = raw_snippet if isinstance(raw_snippet, dict) else {}
            try:
                details[entry["id"]] = VideoDetails(
                    statistics=YouTubeStatistics(
                        view_count=counts.get("viewCount"),
                        like_count=counts.get("likeCount"),
                        comment_count=counts.get("commentCount"),
                    )
                    if isinstance(counts, dict)
                    else None,
                    duration_seconds=parse_duration(
                        content.get("duration") if isinstance(content, dict) else None
                    ),
                    channel_id=snippet.get("channelId"),
                    channel_title=snippet.get("channelTitle"),
                )
            except ValidationError:
                logger.warning("Could not read details for a YouTube video.")
    return details


async def fetch_channel_subscribers(
    channel_ids: list[str], client: httpx.AsyncClient, api_key: str
) -> dict[str, int]:
    """Subscriber counts, as a rough sign of a channel's standing. Hidden counts are skipped."""
    subscribers: dict[str, int] = {}
    unique = list(dict.fromkeys(channel_ids))
    for offset in range(0, len(unique), 50):
        try:
            response = await client.get(
                f"{API_URL}/channels",
                params={
                    "part": "statistics",
                    "id": ",".join(unique[offset : offset + 50]),
                    "key": api_key,
                },
            )
            response.raise_for_status()
            entries = response.json()["items"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            logger.warning("Could not retrieve a batch of YouTube channel statistics.")
            continue
        for entry in entries if isinstance(entries, list) else []:
            counts = entry.get("statistics") if isinstance(entry, dict) else None
            if not isinstance(counts, dict) or counts.get("hiddenSubscriberCount"):
                continue
            try:
                subscribers[entry["id"]] = int(counts["subscriberCount"])
            except (KeyError, TypeError, ValueError):
                continue
    return subscribers


def fetch_transcript(video_id: str, max_chars: int) -> str | None:
    """The start of an English transcript, or None. Blocking: run it in a worker thread."""
    try:
        snippets = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB"])
    # The library is unofficial and raises many error types when YouTube changes or refuses.
    except Exception:
        logger.info("No transcript for %s.", video_id)
        return None
    text = " ".join(snippet.text for snippet in snippets)
    return " ".join(text.split())[:max_chars] or None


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
            "order": target.youtube_search_order,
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

import httpx
from pydantic import HttpUrl

from ..model.content import ContentItem
from ..model.sources import SourceTarget

API_URL = "https://www.googleapis.com/youtube/v3"


async def fetch_youtube(
    target: SourceTarget, client: httpx.AsyncClient, api_key: str
) -> list[ContentItem]:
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

        snippet = entry["snippet"]
        video_id = details["videoId"]
        videos.append(
            ContentItem(
                provider="youtube",
                external_id=video_id,
                content_type="video",
                title=snippet["title"],
                url=HttpUrl(f"https://www.youtube.com/watch?v={video_id}"),
                published_at=details["videoPublishedAt"],
                cover_url=snippet.get("thumbnails", {}).get("high", {}).get("url"),
                snippet=snippet.get("description"),
            )
        )

    return sorted(videos, key=lambda video: video.published_at, reverse=True)

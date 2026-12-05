import httpx
from pydantic import HttpUrl

from ..model.content import ContentItem
from ..model.sources import SourceTarget


async def fetch_hacker_news(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    response = await client.get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={
            "query": target.target,
            "tags": "story",
            "hitsPerPage": target.fetch_limit,
        },
    )
    response.raise_for_status()

    return [
        ContentItem(
            provider="hacker_news",
            external_id=hit["objectID"],
            content_type="post",
            title=hit["title"],
            url=HttpUrl(f"https://news.ycombinator.com/item?id={hit['objectID']}"),
            published_at=hit["created_at"],
        )
        for hit in response.json()["hits"]
        if hit.get("title") and hit.get("created_at")
    ]

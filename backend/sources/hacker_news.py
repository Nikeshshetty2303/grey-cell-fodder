from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl

from ..model.content import ContentItem, ItemSignals
from ..model.sources import SourceTarget

# Stories older than this are rarely worth a "what's new" slot, and a window keeps the
# points floor meaningful: a fresh story has had little time to collect points.
WINDOW_DAYS = 14


async def fetch_hacker_news(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    since = int((datetime.now(UTC) - timedelta(days=WINDOW_DAYS)).timestamp())
    filters = [f"created_at_i>{since}"]
    if target.min_points:
        filters.append(f"points>={target.min_points}")
    response = await client.get(
        "https://hn.algolia.com/api/v1/search_by_date",
        params={
            "query": target.target,
            "tags": "story",
            "hitsPerPage": target.fetch_limit,
            "numericFilters": ",".join(filters),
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
            signals=ItemSignals(points=hit.get("points"), comments=hit.get("num_comments")),
        )
        for hit in response.json()["hits"]
        if hit.get("title") and hit.get("created_at")
    ]

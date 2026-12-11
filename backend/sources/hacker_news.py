import re
from datetime import UTC, datetime, timedelta

import httpx
from pydantic import HttpUrl

from ..model.content import ContentItem, ItemSignals
from ..model.sources import SourceTarget

# Stories older than this are rarely worth a "what's new" slot, and a window keeps the
# points floor meaningful: a fresh story has had little time to collect points.
WINDOW_DAYS = 14


def _same_page(found: object, wanted: str) -> bool:
    """Compare URLs without scheme, www, query, fragment, or trailing slash."""

    def core(url: str) -> str:
        url = url.split("#", 1)[0].split("?", 1)[0]
        return re.sub(r"^https?://(www\.)?", "", url).rstrip("/").casefold()

    return isinstance(found, str) and core(found) == core(wanted)


async def find_discussion(url: str, client: httpx.AsyncClient) -> tuple[int, int] | None:
    """Points and comments of the busiest Hacker News thread for this URL, if one exists."""
    response = await client.get(
        "https://hn.algolia.com/api/v1/search",
        params={"query": url, "restrictSearchableAttributes": "url", "tags": "story"},
    )
    response.raise_for_status()
    hits = [hit for hit in response.json().get("hits", []) if _same_page(hit.get("url"), url)]
    if not hits:
        return None
    best = max(hits, key=lambda hit: hit.get("points") or 0)
    return best.get("points") or 0, best.get("num_comments") or 0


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

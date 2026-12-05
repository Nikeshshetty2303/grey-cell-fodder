import asyncio
from time import monotonic

import httpx

from ..model.content import ContentItem
from ..model.sources import SourceTarget
from ._feed_parser import read_feed

_lock = asyncio.Lock()
_next_request = 0.0


async def fetch_arxiv(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    global _next_request

    # Space out arXiv requests, even if the pipeline starts them concurrently.
    async with _lock:
        await asyncio.sleep(max(0, _next_request - monotonic()))
        try:
            response = await client.get(
                "https://export.arxiv.org/api/query",
                params={
                    "search_query": target.target,
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                    "max_results": target.fetch_limit,
                },
            )
        finally:
            _next_request = monotonic() + 3

    response.raise_for_status()
    return read_feed(response.content, "arxiv", "paper", target.fetch_limit)

from datetime import datetime

import httpx
from pydantic import HttpUrl, ValidationError

from ..model.content import ContentItem, ItemSignals
from ..model.sources import SourceTarget
from ._covers import cover_url

API_URL = "https://huggingface.co/api/daily_papers"
MAX_LIMIT = 100  # the most the endpoint returns in one request


async def fetch_hf_papers(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    """Papers the Hugging Face community submitted and upvoted today, with their AI summary."""
    response = await client.get(API_URL, params={"limit": min(target.fetch_limit, MAX_LIMIT)})
    response.raise_for_status()

    items = []
    for entry in response.json():
        paper = entry.get("paper") if isinstance(entry, dict) else None
        if not isinstance(paper, dict):
            continue
        paper_id = paper.get("id")
        title = paper.get("title") or entry.get("title")
        posted = paper.get("submittedOnDailyAt") or paper.get("publishedAt")
        if not (paper_id and title and posted):
            continue
        try:
            items.append(
                ContentItem(
                    provider="hf_papers",
                    external_id=paper_id,
                    content_type="paper",
                    title=title,
                    url=HttpUrl(f"https://huggingface.co/papers/{paper_id}"),
                    cover_url=cover_url(entry.get("thumbnail")),
                    published_at=datetime.fromisoformat(posted),
                    snippet=paper.get("ai_summary") or paper.get("summary"),
                    signals=ItemSignals(
                        points=paper.get("upvotes"), comments=entry.get("numComments")
                    ),
                )
            )
        except (ValidationError, ValueError):
            continue
    return items

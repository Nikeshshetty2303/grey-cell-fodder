import re
from datetime import UTC, datetime

import feedparser
import httpx
from pydantic import ValidationError

from ..model.content import ContentItem
from ..model.sources import SourceTarget
from ._covers import feed_cover

REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
# A project that tags every day would otherwise fill a lane by itself.
MAX_RELEASES = 3


async def fetch_github_releases(
    target: SourceTarget, client: httpx.AsyncClient
) -> list[ContentItem]:
    """The latest releases of one repository, as `owner/name`, from its public Atom feed."""
    if not REPOSITORY.fullmatch(target.target):
        raise ValueError(f"Not a GitHub repository: {target.target}")
    response = await client.get(f"https://github.com/{target.target}/releases.atom")
    response.raise_for_status()

    items = []
    for entry in feedparser.parse(response.content).entries:
        # Release entries carry only an update time, so the shared feed reader would skip them.
        updated = entry.get("updated_parsed")
        if not (entry.get("title") and entry.get("link") and updated):
            continue
        year, month, day, hour, minute, second = updated[:6]
        content = entry.get("content") or [{}]
        try:
            items.append(
                ContentItem(
                    provider="github",
                    external_id=entry.get("id") or entry.link,
                    content_type="repository",
                    title=f"{target.name} {entry.title} released",
                    url=entry.link,
                    cover_url=feed_cover(entry),
                    published_at=datetime(year, month, day, hour, minute, second, tzinfo=UTC),
                    snippet=content[0].get("value") or entry.get("summary"),
                )
            )
        except ValidationError:
            continue
    items.sort(key=lambda item: item.published_at, reverse=True)
    return items[: min(target.fetch_limit, MAX_RELEASES)]

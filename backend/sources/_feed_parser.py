from datetime import UTC, datetime

import feedparser

from ..model.content import ContentItem
from ..model.sources import ContentType, Provider
from ._covers import feed_cover


def read_feed(
    data: bytes,
    provider: Provider,
    content_type: ContentType,
    limit: int,
) -> list[ContentItem]:
    items = []

    for entry in feedparser.parse(data).entries:
        published = entry.get("published_parsed")
        if not (entry.get("title") and entry.get("link") and published):
            continue
        year, month, day, hour, minute, second = published[:6]

        items.append(
            ContentItem(
                provider=provider,
                external_id=entry.get("id") or entry.link,
                content_type=content_type,
                title=entry.title,
                url=entry.link,
                published_at=datetime(year, month, day, hour, minute, second, tzinfo=UTC),
                cover_url=feed_cover(entry),
                snippet=entry.get("summary"),
                body=(entry.get("content") or [{}])[0].get("value") or None,
            )
        )

    items.sort(key=lambda item: item.published_at, reverse=True)
    return items[:limit]

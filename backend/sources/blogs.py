import ipaddress

import httpx

from ..model.content import ContentItem
from ..model.sources import SourceTarget
from ._feed_parser import read_feed


def blog_feed_url(value: str) -> str:
    """Validate a feed address a reader typed in. Curated defaults are not checked here."""
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise ValueError("Enter the full feed address, starting with https://.") from None
    host = url.host
    try:
        ipaddress.ip_address(host)
        is_address = True
    except ValueError:
        is_address = False
    if (
        url.scheme != "https"
        or url.username
        or url.password
        or url.port not in (None, 443)
        or is_address
        or "." not in host
        or host.endswith((".local", ".internal", ".localhost"))
        or len(value) > 500
    ):
        raise ValueError("Use a public feed address over HTTPS.")
    return str(url)


async def fetch_blog(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    response = await client.get(target.target)
    response.raise_for_status()
    return read_feed(response.content, "blogs", "article", target.fetch_limit)

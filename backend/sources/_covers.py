"""Pick a card image from metadata or markup the source already returned."""

import re
from html.parser import HTMLParser
from ipaddress import ip_address
from typing import Any
from urllib.parse import unquote, urljoin

from pydantic import HttpUrl

_MARKUP_LIMIT = 65_536
_CHUNK = 4096
_DECORATION = re.compile(
    r"(?<![a-z])(?:avatars?|gravatar|favicon|icons?|logos?|badges?|emoji|spacer|pixel|"
    r"tracking|tracker|beacon|1x1|profile[-_ ]?(?:pic|image|photo))(?![a-z])",
    re.I,
)


def cover_url(value: object, base: str = "") -> HttpUrl | None:
    """Bad optional media should never cost the reader the article."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or value.startswith(("#", "?")) or any(c.isspace() for c in value):
        return None
    try:
        url = HttpUrl(urljoin(base, value))
    except ValueError:
        return None
    host = (url.host or "").rstrip(".")
    if (
        url.scheme != "https"
        or url.username
        or url.password
        or url.port != 443
        or "." not in host
        or host.endswith((".local", ".internal", ".localhost"))
        or _DECORATION.search(unquote(str(url)))
    ):
        return None
    try:
        ip_address(host)
    except ValueError:
        return url
    return None


def _small(attrs: dict[str, Any]) -> bool:
    for key, minimum in (("width", 80), ("height", 45)):
        size = re.fullmatch(r"(\d+(?:\.\d+)?)(?:px)?", str(attrs.get(key, "")), re.I)
        if size and float(size[1]) < minimum:
            return True
    return False


class _InlineImage(HTMLParser):
    def __init__(self, base: str) -> None:
        super().__init__()
        self.base = base
        self.url: HttpUrl | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "img" or self.url:
            return
        image = dict(attrs)
        if _small(image) or _DECORATION.search(f"{image.get('class')} {image.get('alt')}"):
            return
        self.url = cover_url(image.get("data-src"), self.base) or cover_url(
            image.get("src"), self.base
        )


def feed_cover(entry: dict[str, Any]) -> HttpUrl | None:
    base = entry["link"]
    for field in ("media_thumbnail", "media_content", "enclosures"):
        for media in entry.get(field, []):
            src = media.get("url") or media.get("href") or ""
            mime = (media.get("type") or "").lower()
            if field != "media_thumbnail" and not (
                media.get("medium") == "image"
                or mime.startswith("image/")
                or (not mime and re.search(r"\.(?:jpe?g|png|webp|avif|gif)(?:[?#]|$)", src, re.I))
            ):
                continue
            if not _small(media):
                url = cover_url(src, base)
                if url:
                    return url

    body = (entry.get("content") or [{}])[0].get("value")
    for markup in (body, entry.get("summary")):
        if not markup or "<img" not in markup[:_MARKUP_LIMIT].lower():
            continue
        parser = _InlineImage(base)
        # Stop near the first usable image, even on posts with a long full-text body.
        for start in range(0, min(len(markup), _MARKUP_LIMIT), _CHUNK):
            try:
                parser.feed(markup[start : start + _CHUNK])
            except (AssertionError, ValueError):
                # HTMLParser can reject malformed declarations in third-party markup.
                break
            if parser.url:
                return parser.url
    return None

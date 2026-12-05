import json
import re

import httpx
from pydantic import BaseModel

from ..model.content import ContentItem
from ..model.sources import USER_TARGET_PREFIX, SourceTarget
from ._feed_parser import read_feed

SUBSTACK_CUSTOM_ORIGIN = "target.substack-custom-domains.com"
HOSTED_PUBLICATION = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.substack\.com")
DOMAIN_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
MAX_FEED_REDIRECTS = 3
PROFILE_HANDLE = re.compile(r"[a-zA-Z0-9]{1,64}")
PROFILE_PRELOAD = re.compile(
    r"""<script\b(?=[^>]*\sid=["']preloads-json["'])[^>]*>(.*?)</script>""",
    re.IGNORECASE | re.DOTALL,
)


class SubstackPublication(BaseModel):
    name: str
    url: str


def parse_profile_publications(html: str) -> list[SubstackPublication]:
    match = PROFILE_PRELOAD.search(html)
    try:
        data = json.loads(match[1]) if match else None
    except ValueError:
        raise httpx.DecodingError("Invalid Substack profile data.") from None
    profile = data.get("profile") if isinstance(data, dict) else None
    if not isinstance(profile, dict):
        raise httpx.DecodingError("Could not read Substack's public profile data.")

    memberships = profile.get("publicationUsers")
    records = [
        profile.get("primaryPublication"),
        *(
            row.get("publication")
            for row in (memberships if isinstance(memberships, list) else [])
            if isinstance(row, dict) and row.get("public") is True
        ),
    ]
    publications: dict[str, SubstackPublication] = {}
    for record in records:
        if not isinstance(record, dict) or record.get("is_private"):
            continue
        name = record.get("name")
        slug = record.get("subdomain")
        custom = record.get("custom_domain")
        if not isinstance(name, str) or not name.strip():
            continue
        hosts = []
        if isinstance(custom, str) and all(
            DOMAIN_LABEL.fullmatch(part) for part in custom.split(".")
        ):
            hosts.append(custom)
        if isinstance(slug, str) and DOMAIN_LABEL.fullmatch(slug):
            hosts.append(f"{slug}.substack.com")
        for host in hosts:
            try:
                feed = publication_feed_url(f"https://{host}")
            except ValueError:
                continue
            homepage = str(feed.copy_with(path="/"))
            publications.setdefault(
                homepage, SubstackPublication(name=name.strip()[:80], url=homepage)
            )
            break
    return list(publications.values())


async def fetch_profile_publications(
    handle: str, client: httpx.AsyncClient
) -> list[SubstackPublication]:
    if not PROFILE_HANDLE.fullmatch(handle):
        raise ValueError("Enter a valid Substack handle.")
    response = await client.get(
        f"https://substack.com/@{handle}", headers={"Accept": "text/html"}, follow_redirects=False
    )
    if response.status_code == 404:
        return []
    response.raise_for_status()
    return parse_profile_publications(response.text)


def publication_feed_url(value: str) -> httpx.URL:
    """Validate a publication homepage or RSS URL and normalize it to /feed."""
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        raise ValueError("Use a Substack publication URL.") from None
    labels = url.raw_host.decode("ascii").split(".")
    if (
        url.scheme != "https"
        or url.userinfo
        or url.port is not None
        or url.path not in ("/", "/feed", "/feed/")
        or url.query
        or url.fragment
        or len(labels) < 2
        or len(url.raw_host) > 253
        or not labels[-1][0:1].isalpha()
        or not all(DOMAIN_LABEL.fullmatch(label) for label in labels)
        or url.host in {"substack.com", "www.substack.com", SUBSTACK_CUSTOM_ORIGIN}
    ):
        raise ValueError("Use a Substack publication homepage or feed over HTTPS.")
    return url.copy_with(path="/feed")


async def _fetch_custom_feed(url: httpx.URL) -> bytes:
    for _ in range(MAX_FEED_REDIRECTS + 1):
        hostname = url.raw_host.decode("ascii")
        origin = hostname if HOSTED_PUBLICATION.fullmatch(hostname) else SUBSTACK_CUSTOM_ORIGIN
        # Dial Substack directly and verify TLS for the publication's hostname.
        # Use a fresh connection so custom domains cannot share an SNI session.
        async with httpx.AsyncClient(timeout=15.0, trust_env=False) as client:
            response = await client.get(
                url.copy_with(host=origin),
                headers={"Host": hostname},
                extensions={"sni_hostname": hostname},
            )
        if not response.has_redirect_location:
            response.raise_for_status()
            return response.content
        try:
            destination = url.join(response.headers["Location"])
            if destination.path not in ("/feed", "/feed/"):
                raise ValueError("Expected a feed redirect.")
            url = publication_feed_url(str(destination))
        except (ValueError, httpx.InvalidURL):
            raise httpx.RequestError("Substack redirected away from a publication feed.") from None
    raise httpx.TooManyRedirects("Too many Substack feed redirects.")


async def fetch_substack(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
    if target.id.startswith(USER_TARGET_PREFIX):
        content = await _fetch_custom_feed(publication_feed_url(target.target))
    else:
        response = await client.get(target.target, follow_redirects=True)
        response.raise_for_status()
        content = response.content
    return read_feed(content, "substack", "article", target.fetch_limit)

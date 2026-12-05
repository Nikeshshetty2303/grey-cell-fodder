import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv

from ..config.domains import DEFAULT_DOMAIN, DiscoveryConfig, DomainProfile, load_domains
from ..model.content import ContentItem
from ..model.sources import Source, SourceTarget
from ..sources.arxiv import fetch_arxiv
from ..sources.hacker_news import fetch_hacker_news
from ..sources.substack import fetch_substack
from ..sources.youtube import fetch_youtube
from .ranking import Candidate, matching_topics, rank_key, select_provider_items

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sources.json"
logger = logging.getLogger(__name__)

TargetFetcher = Callable[[SourceTarget, httpx.AsyncClient], Awaitable[list[ContentItem]]]
DISCOVERY_FETCH_LIMIT = 5
MAX_TARGET_FETCH = 50


def load_sources(profile: DomainProfile | None = None) -> list[Source]:
    if profile is None:
        profile = load_domains()[DEFAULT_DOMAIN]
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    sources = [Source.model_validate(entry) for entry in config.values()]
    for source in sources:
        target_ids = set(profile.targets.get(source.name, []))
        source.targets = [target for target in source.targets if target.id in target_ids]
    return sources


async def fetch_youtube_target(
    target: SourceTarget, client: httpx.AsyncClient
) -> list[ContentItem]:
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        raise RuntimeError("YOUTUBE_API_KEY is not set.")
    return await fetch_youtube(target, client, api_key)


FETCHERS: dict[str, TargetFetcher] = {
    "youtube": fetch_youtube_target,
    "arxiv": fetch_arxiv,
    "substack": fetch_substack,
    "hacker_news": fetch_hacker_news,
}


async def _fetch_saved_targets(
    source: Source, client: httpx.AsyncClient
) -> list[tuple[str, list[ContentItem]]]:
    fetcher = FETCHERS[source.name]
    targets = [target for target in source.targets if target.enabled]
    # Fetch enough candidates to fill the provider when it has only one active target.
    budget = min(MAX_TARGET_FETCH, max(10, source.display_limit or MAX_TARGET_FETCH))
    batches = await asyncio.gather(
        *(
            fetcher(
                target.model_copy(update={"fetch_limit": budget}),
                client,
            )
            for target in targets
        )
    )
    return [(target.id, batch) for target, batch in zip(targets, batches, strict=True)]


async def _fetch_discovery(
    source: Source,
    searches: dict[str, str],
    publications: Sequence[SourceTarget],
    topics: dict[str, list[str]],
    client: httpx.AsyncClient,
) -> list[tuple[ContentItem, str]]:
    if source.name == "youtube" and searches:
        if not os.getenv("YOUTUBE_API_KEY"):
            logger.warning("Skipping YouTube discovery because YOUTUBE_API_KEY is not set.")
            return []
        searches = dict(list(searches.items())[:1])

    targets = [
        SourceTarget(
            id="discovery",
            name=topic,
            kind="search",
            target=query,
            fetch_limit=DISCOVERY_FETCH_LIMIT,
        )
        for topic, query in searches.items()
    ]
    if source.name == "substack":
        seen_feeds = {target.target for target in source.targets if target.enabled}
        for publication in publications:
            if publication.enabled and publication.target not in seen_feeds:
                targets.append(
                    publication.model_copy(update={"fetch_limit": DISCOVERY_FETCH_LIMIT})
                )
                seen_feeds.add(publication.target)

    async def fetch(target: SourceTarget) -> list[tuple[ContentItem, str]]:
        try:
            items = await FETCHERS[source.name](target, client)
        except httpx.HTTPError:
            logger.warning("Discovery fetch failed for %s: %s", source.name, target.name)
            return []
        if target.kind == "feed" and topics:
            items = [
                item
                for item in items
                if matching_topics(f"{item.title} {item.snippet or ''}", topics)
            ]
        return [(item, target.name) for item in items]

    batches = await asyncio.gather(*(fetch(target) for target in targets))
    return [candidate for batch in batches for candidate in batch]


async def refresh_feed(
    sources: list[Source],
    profile: DiscoveryConfig,
    *,
    discover: bool = False,
    substack_publications: Sequence[SourceTarget] = (),
) -> tuple[list[ContentItem], dict[str, tuple[int, int]]]:
    load_dotenv()
    queries = (
        {str(provider): searches for provider, searches in profile.queries.items()}
        if discover
        else {}
    )
    discovery_feeds = substack_publications if discover else ()
    enabled = [
        source
        for source in sources
        if source.enabled
        and (
            source.name in queries
            or (source.name == "substack" and discovery_feeds)
            or any(target.enabled for target in source.targets)
        )
    ]
    now = datetime.now(UTC)

    for source in enabled:
        if source.name not in FETCHERS:
            raise RuntimeError(f"No fetcher registered for {source.name}.")

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:

        async def select(source: Source) -> tuple[list[Candidate], tuple[int, int]]:
            usual, discoveries = await asyncio.gather(
                _fetch_saved_targets(source, client),
                _fetch_discovery(
                    source, queries.get(source.name, {}), discovery_feeds, profile.topics, client
                ),
            )
            return select_provider_items(
                usual, discoveries, profile.topics, now, source.display_limit
            )

        batches = await asyncio.gather(*(select(source) for source in enabled))

    coverage: dict[str, tuple[int, int]] = {
        source.name: (represented, total)
        for source, (_, (represented, total)) in zip(enabled, batches, strict=True)
        if represented < total
    }
    ranked = sorted(
        (candidate for batch, _ in batches for candidate in batch), key=rank_key, reverse=True
    )
    return [candidate.item for candidate in ranked], coverage

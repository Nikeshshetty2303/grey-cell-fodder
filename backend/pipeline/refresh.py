import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError

from ..config.domains import DEFAULT_DOMAIN, DiscoveryConfig, DomainProfile, load_domains
from ..model.content import ContentItem
from ..model.sources import Source, SourceTarget
from ..model.youtube_discovery import YouTubeSearch
from ..sources.arxiv import fetch_arxiv
from ..sources.hacker_news import fetch_hacker_news
from ..sources.substack import fetch_substack
from ..sources.tavily import search_substack, tavily_api_key, tavily_search_enabled
from ..sources.youtube import fetch_youtube, fetch_youtube_statistics
from .ranking import Candidate, discovery_order, rank_key, select_provider_items
from .youtube_discovery import collect_candidates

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
    client: httpx.AsyncClient,
    now: datetime,
) -> list[tuple[ContentItem, str]]:
    if source.name == "substack":
        key = tavily_api_key() if tavily_search_enabled() else None
        if not searches or not key:
            return []
        topic, query = next(iter(searches.items()))
        try:
            items = await search_substack(query, client, key, now)
        except (httpx.HTTPError, ValidationError):
            logger.warning("Public Substack discovery failed. Continuing with selected sources.")
            return []
        return [(item, topic) for item in items]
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

    async def fetch(target: SourceTarget) -> list[tuple[ContentItem, str]]:
        try:
            items = await FETCHERS[source.name](target, client)
        except httpx.HTTPError:
            logger.warning("Discovery fetch failed for %s: %s", source.name, target.name)
            return []
        return [(item, target.name) for item in items]

    batches = await asyncio.gather(*(fetch(target) for target in targets))
    return [candidate for batch in batches for candidate in batch]


async def refresh_feed(
    sources: list[Source],
    profile: DiscoveryConfig,
    *,
    discover: bool = False,
    youtube_search: YouTubeSearch | None = None,
) -> tuple[list[ContentItem], dict[str, tuple[int, int]]]:
    load_dotenv()
    queries = (
        {str(provider): searches for provider, searches in profile.queries.items()}
        if discover
        else {}
    )
    if "substack" in queries and (not tavily_search_enabled() or not tavily_api_key()):
        queries.pop("substack")
    queries.pop("youtube", None)
    youtube_search = youtube_search if discover else None
    enabled = [
        source
        for source in sources
        if source.enabled
        and (
            source.name in queries
            or (source.name == "youtube" and youtube_search is not None)
            or any(target.enabled for target in source.targets)
        )
    ]
    now = datetime.now(UTC)

    for source in enabled:
        if source.name not in FETCHERS:
            raise RuntimeError(f"No fetcher registered for {source.name}.")

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:

        async def select(source: Source) -> tuple[list[Candidate], tuple[int, int]]:
            if source.name == "youtube" and youtube_search is not None:
                usual, found = await asyncio.gather(
                    _fetch_saved_targets(source, client),
                    collect_candidates(youtube_search, FETCHERS["youtube"], client),
                )
                discovered = [(item, evidence.concepts[0]) for item, evidence in found.values()]
                results, coverage = select_provider_items(
                    usual,
                    discovered,
                    profile.topics,
                    now,
                    source.display_limit,
                    selected_share=30,
                    preserve_discovery_order=True,
                )
                selected_ids = {item.external_id for _, items in usual for item in items}
                shown_ids = {candidate.item.external_id for candidate in results}
                youtube_search.trace.selected_overlap = len(selected_ids & found.keys())
                for video_id, (_, evidence) in found.items():
                    evidence.from_selected_channel = video_id in selected_ids
                    evidence.shown = video_id in shown_ids
                return results, coverage
            usual, discoveries = await asyncio.gather(
                _fetch_saved_targets(source, client),
                _fetch_discovery(source, queries.get(source.name, {}), client, now),
            )
            return select_provider_items(
                usual, discoveries, profile.topics, now, source.display_limit
            )

        batches = await asyncio.gather(*(select(source) for source in enabled))
        ranked = sorted(
            (candidate for batch, _ in batches for candidate in batch), key=rank_key, reverse=True
        )
        # Retain mixed-feed slots and order the YouTube discoveries within their own slots.
        native = iter(
            sorted(
                (candidate for candidate in ranked if candidate.discovery_position is not None),
                key=discovery_order,
            )
        )
        items = [
            (next(native) if candidate.discovery_position is not None else candidate).item
            for candidate in ranked
        ]
        api_key = os.getenv("YOUTUBE_API_KEY")
        if api_key:
            video_ids = [item.external_id for item in items if item.provider == "youtube"]
            statistics = await fetch_youtube_statistics(video_ids, client, api_key)
            for item in items:
                if item.provider == "youtube":
                    item.youtube_statistics = statistics.get(item.external_id)

    coverage: dict[str, tuple[int, int]] = {
        source.name: (represented, total)
        for source, (_, (represented, total)) in zip(enabled, batches, strict=True)
        if represented < total
    }
    return items, coverage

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

from ..config.domains import (
    DEFAULT_DOMAIN,
    DiscoveryConfig,
    DomainProfile,
    QualityConfig,
    load_domains,
)
from ..model.content import ContentItem, ItemSignals
from ..model.sources import Source, SourceTarget
from ..model.youtube_discovery import YouTubeCandidate, YouTubeSearch
from ..sources.arxiv import fetch_arxiv
from ..sources.blogs import fetch_blog
from ..sources.github import fetch_github_releases
from ..sources.hacker_news import fetch_hacker_news
from ..sources.hf_papers import fetch_hf_papers
from ..sources.substack import fetch_substack
from ..sources.tavily import search_substack, tavily_api_key, tavily_search_enabled
from ..sources.youtube import fetch_youtube, fetch_youtube_details
from .lanes import RankingContext, allocate
from .ranking import Candidate, select_provider_items
from .youtube_discovery import collect_candidates

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sources.json"
logger = logging.getLogger(__name__)

TargetFetcher = Callable[[SourceTarget, httpx.AsyncClient], Awaitable[list[ContentItem]]]
DISCOVERY_FETCH_LIMIT = 5
MAX_TARGET_FETCH = 50
# Each provider hands the lane stage this many candidates. The stage picks what is shown.
POOL_LIMIT = 40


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
    "hf_papers": fetch_hf_papers,
    "blogs": fetch_blog,
    "github": fetch_github_releases,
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
    quality: QualityConfig,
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
            min_points=quality.min_hn_points if source.name == "hacker_news" else 0,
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


async def _add_youtube_details(candidates: list[Candidate], client: httpx.AsyncClient) -> None:
    """Fetch stats and duration for every YouTube candidate, because ranking needs them."""
    api_key = os.getenv("YOUTUBE_API_KEY")
    video_ids = [c.item.external_id for c in candidates if c.item.provider == "youtube"]
    if not api_key or not video_ids:
        return
    details = await fetch_youtube_details(video_ids, client, api_key)
    for candidate in candidates:
        found = details.get(candidate.item.external_id)
        if candidate.item.provider == "youtube" and found:
            candidate.item.youtube_statistics = found.statistics
            candidate.item.signals = ItemSignals(duration_seconds=found.duration_seconds)


def _coverage(
    selected: list[Candidate], followed: dict[str, set[str]]
) -> dict[str, tuple[int, int]]:
    """Providers where some followed targets with results have no item in the feed."""
    shown: dict[str, set[str]] = {}
    for candidate in selected:
        shown.setdefault(candidate.item.provider, set()).update(candidate.targets)
    return {
        provider: (len(shown.get(provider, set()) & targets), len(targets))
        for provider, targets in followed.items()
        if len(shown.get(provider, set()) & targets) < len(targets)
    }


async def refresh_feed(
    sources: list[Source],
    profile: DiscoveryConfig,
    *,
    discover: bool = False,
    youtube_search: YouTubeSearch | None = None,
    ranking: RankingContext | None = None,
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
    if ranking is None:
        ranking = RankingContext.build(
            [],
            QualityConfig(),
            profile.topics,
            {},
            {},
            sum(source.display_limit or 10 for source in enabled) or 10,
        )

    for source in enabled:
        if source.name not in FETCHERS:
            raise RuntimeError(f"No fetcher registered for {source.name}.")

    followed: dict[str, set[str]] = {}
    youtube_found: dict[str, tuple[ContentItem, YouTubeCandidate]] = {}
    youtube_followed_ids: set[str] = set()

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:

        async def pool(source: Source) -> list[Candidate]:
            if source.name == "youtube" and youtube_search is not None:
                usual, found = await asyncio.gather(
                    _fetch_saved_targets(source, client),
                    collect_candidates(youtube_search, FETCHERS["youtube"], client),
                )
                youtube_found.update(found)
                youtube_followed_ids.update(
                    item.external_id for _, items in usual for item in items
                )
                discoveries = [(item, evidence.concepts[0]) for item, evidence in found.values()]
                preserve_order = True
            else:
                usual, discoveries = await asyncio.gather(
                    _fetch_saved_targets(source, client),
                    _fetch_discovery(
                        source, queries.get(source.name, {}), client, now, ranking.quality
                    ),
                )
                preserve_order = False
            followed[source.name] = {target for target, items in usual if items}
            pooled, _ = select_provider_items(
                usual,
                discoveries,
                ranking.topics,
                now,
                POOL_LIMIT,
                preserve_discovery_order=preserve_order,
            )
            return pooled

        batches = await asyncio.gather(*(pool(source) for source in enabled))
        candidates = [candidate for batch in batches for candidate in batch]
        await _add_youtube_details(candidates, client)

    caps: dict[str, int | None] = {source.name: source.display_limit for source in enabled}
    selected = allocate(candidates, ranking, now, caps)

    if youtube_search is not None:
        shown_ids = {c.item.external_id for c in selected if c.item.provider == "youtube"}
        youtube_search.trace.selected_overlap = len(youtube_followed_ids & youtube_found.keys())
        for video_id, (_, evidence) in youtube_found.items():
            evidence.from_selected_channel = video_id in youtube_followed_ids
            evidence.shown = video_id in shown_ids

    return [candidate.item for candidate in selected], _coverage(selected, followed)

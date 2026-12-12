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
    DiscoveryQuery,
    DomainProfile,
    QualityConfig,
    load_domains,
)
from ..model.content import ContentItem, ItemSignals
from ..model.sources import Source, SourceTarget
from ..model.usage import RunUsage
from ..model.youtube_discovery import YouTubeCandidate, YouTubeSearch
from ..sources.arxiv import fetch_arxiv
from ..sources.blogs import fetch_blog
from ..sources.github import fetch_github_releases
from ..sources.hacker_news import fetch_hacker_news, find_discussion
from ..sources.hf_papers import fetch_hf_papers
from ..sources.substack import fetch_substack
from ..sources.tavily import search_substack, tavily_api_key, tavily_search_enabled
from ..sources.youtube import (
    fetch_channel_subscribers,
    fetch_transcript,
    fetch_youtube,
    fetch_youtube_details,
)
from .judge import BATCH_SIZE, TRANSCRIPT_CHARS, JudgeRun, judge_items
from .lanes import RankingContext, allocate, shortlist
from .ranking import Candidate, merge_candidates
from .youtube_discovery import collect_candidates

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sources.json"
logger = logging.getLogger(__name__)

TargetFetcher = Callable[[SourceTarget, httpx.AsyncClient], Awaitable[list[ContentItem]]]
DISCOVERY_FETCH_LIMIT = 5
# arXiv is asked once, with every topic in one query, so that one answer needs more room.
DISCOVERY_FETCH_LIMITS = {"arxiv": 15}
MAX_TARGET_FETCH = 50
# Articles have no engagement of their own, so their Hacker News threads stand in for it.
ARTICLE_PROVIDERS = frozenset({"blogs", "substack"})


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
    searches: list[DiscoveryQuery],
    client: httpx.AsyncClient,
    now: datetime,
    quality: QualityConfig,
) -> list[tuple[ContentItem, str]]:
    if source.name == "substack":
        key = tavily_api_key() if tavily_search_enabled() else None
        if not searches or not key:
            return []
        first = searches[0]
        try:
            items = await search_substack(first.query, client, key, now)
        except (httpx.HTTPError, ValidationError):
            logger.warning("Public Substack discovery failed. Continuing with selected sources.")
            return []
        return [(item, first.topic) for item in items]
    targets = [
        SourceTarget(
            id="discovery",
            name=search.topic,
            kind="search",
            target=search.query,
            fetch_limit=DISCOVERY_FETCH_LIMITS.get(source.name, DISCOVERY_FETCH_LIMIT),
            min_points=quality.min_hn_points if source.name == "hacker_news" else 0,
        )
        for search in searches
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
    channels = [found.channel_id for found in details.values() if found.channel_id]
    subscribers = await fetch_channel_subscribers(channels, client, api_key) if channels else {}
    for candidate in candidates:
        found = details.get(candidate.item.external_id)
        if candidate.item.provider == "youtube" and found:
            candidate.item.youtube_statistics = found.statistics
            candidate.item.channel = found.channel_title
            candidate.item.signals = ItemSignals(
                duration_seconds=found.duration_seconds,
                author=found.channel_title,
                subscribers=subscribers.get(found.channel_id or ""),
            )


async def _add_discussions(candidates: list[Candidate], client: httpx.AsyncClient) -> None:
    limit = asyncio.Semaphore(8)

    async def one(candidate: Candidate) -> None:
        async with limit:
            try:
                found = await find_discussion(str(candidate.item.url), client)
            except (httpx.HTTPError, ValueError):
                return
        if found:
            points, comments = found
            signals = candidate.item.signals or ItemSignals()
            candidate.item.signals = signals.model_copy(
                update={"discussion_points": points, "discussion_comments": comments}
            )

    await asyncio.gather(*(one(candidate) for candidate in candidates))


async def _transcripts(items: list[ContentItem]) -> dict[str, str]:
    limit = asyncio.Semaphore(4)

    async def one(item: ContentItem) -> tuple[str, str | None]:
        async with limit:
            text = await asyncio.to_thread(fetch_transcript, item.external_id, TRANSCRIPT_CHARS)
        return item.external_id, text

    pairs = await asyncio.gather(*(one(item) for item in items))
    return {video_id: text for video_id, text in pairs if text}


async def _judge(
    candidates: list[Candidate],
    ranking: RankingContext,
    judge: JudgeRun,
    client: httpx.AsyncClient,
    now: datetime,
    caps: dict[str, int | None],
) -> None:
    """Read the likeliest candidates closely: discussions, transcripts, then the judge.

    A second pass judges items that would now be shown without a reading, because judged items
    that dropped out leave room for unjudged ones further down.
    """
    picks = shortlist(candidates, ranking, now)
    await _add_discussions([c for c in picks if c.item.provider in ARTICLE_PROVIDERS], client)
    for _ in range(2):
        pending = [
            c.item for c in picks if (c.item.provider, c.item.external_id) not in ranking.judgments
        ][: judge.gateway.remaining * BATCH_SIZE]
        if not pending:
            return
        transcripts = await _transcripts([item for item in pending if item.provider == "youtube"])
        found = await judge_items(pending, judge.persona, judge.gateway, client, transcripts)
        ranking.judgments.update(found)
        judge.new.update(found)
        picks = allocate(candidates, ranking, now, caps)


def quota_counter(usage: RunUsage) -> Callable[[httpx.Request], Awaitable[None]]:
    """Count YouTube Data API units as requests go out. Google does not report them for keys."""

    async def count(request: httpx.Request) -> None:
        if request.url.host == "www.googleapis.com" and request.url.path.startswith("/youtube/v3/"):
            usage.youtube_units += 100 if request.url.path.endswith("/search") else 1

    return count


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
    judge: JudgeRun | None = None,
    usage: RunUsage | None = None,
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

    hooks = {"request": [quota_counter(usage)]} if usage is not None else {}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, event_hooks=hooks) as client:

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
                        source, queries.get(source.name, []), client, now, ranking.quality
                    ),
                )
                preserve_order = False
            followed[source.name] = {target for target, items in usual if items}
            # Nothing is cut here: engagement is only known once stats arrive, and the lane
            # stage needs every candidate to compare them.
            return merge_candidates(
                usual, discoveries, ranking.topics, preserve_discovery_order=preserve_order
            )

        batches = await asyncio.gather(*(pool(source) for source in enabled))
        candidates = [candidate for batch in batches for candidate in batch]
        await _add_youtube_details(candidates, client)
        caps: dict[str, int | None] = {source.name: source.display_limit for source in enabled}
        if judge is not None:
            await _judge(candidates, ranking, judge, client, now, caps)

    selected = allocate(candidates, ranking, now, caps)

    if youtube_search is not None:
        shown_ids = {c.item.external_id for c in selected if c.item.provider == "youtube"}
        youtube_search.trace.selected_overlap = len(youtube_followed_ids & youtube_found.keys())
        for video_id, (_, evidence) in youtube_found.items():
            evidence.from_selected_channel = video_id in youtube_followed_ids
            evidence.shown = video_id in shown_ids

    return [candidate.item for candidate in selected], _coverage(selected, followed)

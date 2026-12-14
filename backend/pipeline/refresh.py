import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import httpx
from dotenv import load_dotenv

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
from .lanes import RankingContext, allocate, explain_run, shortlist, snapshot
from .ranking import Candidate, merge_candidates
from .youtube_discovery import collect_candidates

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sources.json"
logger = logging.getLogger(__name__)

TargetFetcher = Callable[[SourceTarget, httpx.AsyncClient], Awaitable[list[ContentItem]]]
DISCOVERY_FETCH_LIMIT = 5
# arXiv is asked once, with every topic in one query, so that one answer needs more room.
DISCOVERY_FETCH_LIMITS = {"arxiv": 15}
MAX_TARGET_FETCH = 50
# Read this many recent items per target, however much of it the reader wants shown.
TARGET_FETCH = 20
# Articles have no engagement of their own, so their Hacker News threads stand in for it.
ARTICLE_PROVIDERS = frozenset({"blogs", "substack"})

# Adapters parse third-party JSON and feeds, and can also report missing configuration.
FETCH_ERRORS = (
    httpx.HTTPError,
    httpx.InvalidURL,
    ValueError,
    LookupError,
    TypeError,
    AttributeError,
    OverflowError,
    RuntimeError,
)


@dataclass
class SourceReport:
    attempts: int = 0
    failed: int = 0
    fetched: int = 0
    shown: int = 0
    duration_ms: int = 0
    error: str | None = None

    @property
    def status(self) -> str:
        if not self.failed:
            return "ok"
        return "failed" if self.failed == self.attempts else "partial"

    async def fetch(self, request: Awaitable[list[ContentItem]]) -> list[ContentItem] | None:
        """None means a failed target. An empty list is a successful fetch."""
        try:
            items = await request
        except FETCH_ERRORS as exc:
            # These usually mean an adapter bug rather than a bad feed, so keep the traceback.
            if isinstance(exc, TypeError | AttributeError | LookupError):
                logger.warning("Unexpected %s in an adapter", type(exc).__name__, exc_info=True)
            # Exception messages can contain URLs with API keys.
            if isinstance(exc, httpx.HTTPStatusError):
                reason = f"HTTP {exc.response.status_code}"
            elif isinstance(exc, httpx.TimeoutException):
                reason = "timeout"
            elif isinstance(exc, httpx.HTTPError | RuntimeError):
                reason = "unavailable"
            else:
                reason = "invalid response"
            self.record_failure(reason)
            return None
        self.attempts += 1
        self.fetched += len(items)
        return items

    def record_failure(self, reason: str) -> None:
        self.attempts += 1
        self.failed += 1
        self.error = reason if self.error in (None, reason) else "multiple errors"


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
    source: Source, client: httpx.AsyncClient, report: SourceReport
) -> list[tuple[str, list[ContentItem]]]:
    fetcher = FETCHERS[source.name]
    targets = [target for target in source.targets if target.enabled]

    async def fetch(target: SourceTarget) -> list[ContentItem] | None:
        # A wide display may need more candidates, but a narrow one must not shrink the pool.
        budget = max(TARGET_FETCH, target.fetch_limit)
        request = target.model_copy(update={"fetch_limit": min(MAX_TARGET_FETCH, budget)})
        return await report.fetch(fetcher(request, client))

    batches = await asyncio.gather(*(fetch(target) for target in targets))
    return [
        (target.id, batch)
        for target, batch in zip(targets, batches, strict=True)
        if batch is not None
    ]


async def _fetch_discovery(
    source: Source,
    searches: list[DiscoveryQuery],
    client: httpx.AsyncClient,
    now: datetime,
    quality: QualityConfig,
    report: SourceReport,
) -> list[tuple[ContentItem, str]]:
    if source.name == "substack":
        key = tavily_api_key() if tavily_search_enabled() else None
        if not searches or not key:
            return []
        first = searches[0]
        items = await report.fetch(search_substack(first.query, client, key, now))
        return [(item, first.topic) for item in items or []]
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
        items = await report.fetch(FETCHERS[source.name](target, client))
        return [(item, target.name) for item in items or []]

    batches = await asyncio.gather(*(fetch(target) for target in targets))
    return [candidate for batch in batches for candidate in batch]


async def _add_youtube_details(candidates: list[Candidate], client: httpx.AsyncClient) -> bool:
    """Fetch stats and duration for every YouTube candidate. False when the details call failed."""
    api_key = os.getenv("YOUTUBE_API_KEY")
    video_ids = [c.item.external_id for c in candidates if c.item.provider == "youtube"]
    if not api_key or not video_ids:
        return True
    try:
        details = await fetch_youtube_details(video_ids, client, api_key)
    except FETCH_ERRORS:
        logger.warning("YouTube details unavailable. Ranking with the original video metadata.")
        return False
    channels = [found.channel_id for found in details.values() if found.channel_id]
    try:
        subscribers = await fetch_channel_subscribers(channels, client, api_key) if channels else {}
    except FETCH_ERRORS:
        logger.warning("YouTube subscriber counts unavailable.")
        subscribers = {}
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
    return True


async def _add_discussions(candidates: list[Candidate], client: httpx.AsyncClient) -> None:
    limit = asyncio.Semaphore(8)

    async def one(candidate: Candidate) -> None:
        async with limit:
            try:
                found = await find_discussion(str(candidate.item.url), client)
            except FETCH_ERRORS:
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
            try:
                text = await asyncio.to_thread(fetch_transcript, item.external_id, TRANSCRIPT_CHARS)
            except FETCH_ERRORS:
                logger.warning("YouTube transcript unavailable. Using the description.")
                text = None
        return item.external_id, text

    pairs = await asyncio.gather(*(one(item) for item in items))
    return {video_id: text for video_id, text in pairs if text}


async def _judge(
    candidates: list[Candidate],
    ranking: RankingContext,
    judge: JudgeRun,
    client: httpx.AsyncClient,
    now: datetime,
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
        picks = allocate(candidates, ranking, now)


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
    reports: dict[str, SourceReport] | None = None,
    record: dict[str, object] | None = None,
) -> tuple[list[ContentItem], dict[str, tuple[int, int]]]:
    """`record`, when given, receives the run's funnel and a replayable candidate snapshot."""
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
            20,
        )

    for source in enabled:
        if source.name not in FETCHERS:
            raise RuntimeError(f"No fetcher registered for {source.name}.")

    followed: dict[str, set[str]] = {}
    if reports is None:
        reports = {}
    youtube_found: dict[str, tuple[ContentItem, YouTubeCandidate]] = {}
    youtube_followed_ids: set[str] = set()

    hooks = {"request": [quota_counter(usage)]} if usage is not None else {}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, event_hooks=hooks) as client:

        async def pool(source: Source) -> list[Candidate]:
            start = monotonic()
            report = SourceReport()
            reports[source.name] = report
            if source.name == "youtube" and youtube_search is not None:

                async def search(target: SourceTarget) -> list[ContentItem] | None:
                    return await report.fetch(FETCHERS["youtube"](target, client))

                usual, found = await asyncio.gather(
                    _fetch_saved_targets(source, client, report),
                    collect_candidates(youtube_search, search),
                )
                youtube_found.update(found)
                youtube_followed_ids.update(
                    item.external_id for _, items in usual for item in items
                )
                discoveries = [(item, evidence.concepts[0]) for item, evidence in found.values()]
                preserve_order = True
            else:
                usual, discoveries = await asyncio.gather(
                    _fetch_saved_targets(source, client, report),
                    _fetch_discovery(
                        source, queries.get(source.name, []), client, now, ranking.quality, report
                    ),
                )
                preserve_order = False
            report.duration_ms = round((monotonic() - start) * 1000)
            if report.failed:
                logger.warning(
                    "%s: %d/%d fetches failed (%s)",
                    source.name,
                    report.failed,
                    report.attempts,
                    report.error,
                )
            followed[source.name] = {target for target, items in usual if items}
            # Nothing is cut here: engagement is only known once stats arrive, and the lane
            # stage needs every candidate to compare them.
            return merge_candidates(
                usual, discoveries, ranking.topics, preserve_discovery_order=preserve_order
            )

        batches = await asyncio.gather(*(pool(source) for source in enabled))
        candidates = [candidate for batch in batches for candidate in batch]
        gates = ranking
        if not await _add_youtube_details(candidates, client):
            # No video can prove its views, so one failed call must not empty the YouTube lane.
            reports["youtube"].record_failure("view counts unavailable")
            gates = replace(
                ranking, quality=ranking.quality.model_copy(update={"min_video_views": 0})
            )
        if judge is not None:
            await _judge(candidates, gates, judge, client, now)

    selected = allocate(candidates, gates, now)
    if record is not None:
        record["funnel"] = explain_run(candidates, gates, now, selected)
        record["pool"] = snapshot(candidates, gates, now)
    for candidate in selected:
        reports[candidate.item.provider].shown += 1

    if youtube_search is not None:
        shown_ids = {c.item.external_id for c in selected if c.item.provider == "youtube"}
        youtube_search.trace.selected_overlap = len(youtube_followed_ids & youtube_found.keys())
        for video_id, (_, evidence) in youtube_found.items():
            evidence.from_selected_channel = video_id in youtube_followed_ids
            evidence.shown = video_id in shown_ids

    return [candidate.item for candidate in selected], _coverage(selected, followed)

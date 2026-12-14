import json
import os
import re
from collections.abc import AsyncIterator
from dataclasses import asdict
from datetime import datetime
from threading import Lock
from typing import Annotated, Literal, Self
from uuid import UUID

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import (
    BaseModel,
    Field,
    NonNegativeInt,
    PositiveInt,
    StringConstraints,
    field_validator,
    model_validator,
)
from starlette.concurrency import run_in_threadpool

from ..config.domains import (
    DEFAULT_DOMAIN,
    DiscoveryConfig,
    DomainProfile,
    Topic,
    Topics,
    build_discovery,
    load_domains,
)
from ..llm.gateway import (
    Gateway,
    configured_models,
    fetch_key_status,
    free_requests_left,
    openrouter_key,
    request_budget,
)
from ..model.content import ContentItem
from ..model.sources import (
    USER_TARGET_PREFIX,
    FeedSize,
    Source,
    SourceTarget,
    SourceWeight,
    TargetKind,
)
from ..model.usage import RunUsage
from ..model.youtube_discovery import YouTubeDiscovery, YouTubeSearch
from ..pipeline.affinity import describe_preferences, learn_preferences
from ..pipeline.judge import JudgeRun
from ..pipeline.lanes import RankingContext
from ..pipeline.refresh import SourceReport, load_sources, refresh_feed
from ..pipeline.youtube_discovery import plan_queries
from ..sources.blogs import blog_feed_url
from ..sources.github import REPOSITORY
from ..sources.substack import (
    SubstackPublication,
    fetch_profile_publications,
    publication_feed_url,
)
from ..sources.tavily import tavily_api_key, tavily_search_enabled
from ..storage.candidate_pools import save_pool
from ..storage.feedback import Feedback, list_saved_items, record_feedback
from ..storage.judgments import llm_requests_today, load_judgments, log_llm_calls, save_judgments
from ..storage.persona import MAX_STATED_CHARS, SECTION_MARKERS, read_persona, refresh_persona
from ..storage.ratings import RatedItem, Rating, list_ratings, record_rating
from ..storage.run_history import RANKER_VERSION, SavedRun, clear_runs, list_runs, save_run
from ..storage.seen import reaction_history, reset_memory, seen_history
from ..storage.source_preferences import (
    advance_youtube_rotation,
    read_preferences,
    write_preferences,
)
from ..storage.usage import log_api_usage

router = APIRouter()
_RUN_LOCK = Lock()

ManagedProvider = Literal[
    "youtube", "arxiv", "substack", "hacker_news", "hf_papers", "blogs", "github"
]
TARGET_KINDS: dict[str, TargetKind] = {
    "youtube": "channel",
    "arxiv": "search",
    "substack": "feed",
    "hacker_news": "search",
    "hf_papers": "feed",
    "blogs": "feed",
    "github": "feed",
}


class CustomTarget(BaseModel):
    id: UUID
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    target: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    enabled: bool = True


class ProviderSettings(BaseModel):
    enabled: bool | None = None
    weight: SourceWeight | None = None
    # Settings saved before ADR 0035 hold a per-source item limit. It becomes a weight once.
    display_limit: PositiveInt | None = Field(default=None, exclude=True)
    defaults: dict[str, bool] = Field(default_factory=dict)
    custom: list[CustomTarget] = Field(default_factory=list, max_length=50)
    discovery: list[CustomTarget] = Field(default_factory=list, max_length=25)

    @model_validator(mode="after")
    def limit_to_weight(self) -> Self:
        if self.weight is None and self.display_limit is not None:
            limit = self.display_limit
            self.weight = "less" if limit <= 5 else "more" if limit >= 15 else "normal"
        return self

    @field_validator("custom", "discovery")
    @classmethod
    def unique_ids(cls, targets: list[CustomTarget]) -> list[CustomTarget]:
        if len({target.id for target in targets}) != len(targets):
            raise ValueError("Duplicate custom target ID")
        return targets


class SourcePreferences(BaseModel):
    providers: dict[ManagedProvider, ProviderSettings] = Field(default_factory=dict)
    discover: bool = False
    topics: Topics | None = None
    feed_size: FeedSize = 40


class SavedSourcePreferences(SourcePreferences):
    revision: NonNegativeInt


class EmptyDiscoveryRun(BaseModel):
    items: list[ContentItem] = Field(default_factory=list)
    youtube_discovery: YouTubeDiscovery


@router.get("/domains", response_model=dict[str, DomainProfile])
def domains() -> dict[str, DomainProfile]:
    load_dotenv()
    profiles = load_domains()
    if not (tavily_search_enabled() and tavily_api_key()):
        for profile in profiles.values():
            profile.discovery.queries.pop("substack", None)
    return profiles


@router.get("/substack/publications", response_model=list[SubstackPublication])
async def substack_publications(handle: str) -> list[SubstackPublication]:
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            return await fetch_profile_publications(handle, client)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    except httpx.HTTPError:
        raise HTTPException(
            502, "Could not look up publications for that Substack profile."
        ) from None


def domain_profile(domain: str = DEFAULT_DOMAIN) -> DomainProfile:
    profile = load_domains().get(domain)
    if profile is None:
        raise HTTPException(404, "Unknown domain.")
    return profile


@router.get("/sources", response_model=list[Source])
def sources(profile: Annotated[DomainProfile, Depends(domain_profile)]) -> list[Source]:
    return load_sources(profile)


def _custom_target(provider: str, custom: CustomTarget) -> SourceTarget:
    address = custom.target
    if provider == "substack":
        try:
            address = str(publication_feed_url(address))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    if provider == "youtube" and not re.fullmatch(r"@[^\s/@?#]+", address):
        raise HTTPException(422, "Enter a YouTube channel handle starting with @.")
    if provider == "blogs":
        try:
            address = blog_feed_url(address)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
    if provider == "github" and not REPOSITORY.fullmatch(address):
        raise HTTPException(422, "Enter a GitHub repository as owner/name.")
    if provider == "hf_papers":
        raise HTTPException(422, "Hugging Face Daily Papers has no targets to add.")
    return SourceTarget(
        id=f"{USER_TARGET_PREFIX}{custom.id}",
        name=custom.name,
        kind=TARGET_KINDS[provider],
        target=address,
        enabled=custom.enabled,
    )


def _selected_preferences(
    settings: dict[ManagedProvider, ProviderSettings],
) -> dict[ManagedProvider, ProviderSettings]:
    substack = settings.get("substack")
    if substack and substack.discovery:
        custom = list(substack.custom)
        ids = {target.id for target in custom}
        feeds = {_custom_target("substack", target).target for target in custom}
        # A publication already in Sources keeps its existing activation and identity.
        for target in substack.discovery:
            feed = _custom_target("substack", target).target
            if target.id not in ids and feed not in feeds:
                custom.append(target)
                ids.add(target.id)
                feeds.add(feed)
        if len(custom) > 50:
            raise HTTPException(422, "Substack can have up to 50 selected publications.")
        merged = substack.model_copy(update={"custom": custom, "discovery": []})
        return {**settings, "substack": merged}
    return settings


def _validate_target_limits(provider: str, preferences: ProviderSettings) -> None:
    if provider != "substack" and len(preferences.custom) > 25:
        raise HTTPException(422, "A provider can have up to 25 added targets.")
    if preferences.discovery and provider != "substack":
        raise HTTPException(422, "Discovery publications are available for Substack only.")


def configure_sources(
    settings: dict[ManagedProvider, ProviderSettings], profile: DomainProfile | None = None
) -> list[Source]:
    configured = load_sources(profile)
    by_provider = {source.name: source for source in configured}
    for provider, preferences in _selected_preferences(settings).items():
        _validate_target_limits(provider, preferences)
        source = by_provider.get(provider)
        if source is None:
            continue
        if preferences.enabled is not None:
            source.enabled = preferences.enabled
        if preferences.weight is not None:
            source.weight = preferences.weight
        for default in source.targets:
            default.enabled = preferences.defaults.get(default.id, default.enabled)
        source.targets.extend(_custom_target(provider, custom) for custom in preferences.custom)
    return configured


def _topics_from_concepts(concepts: object, profile: DomainProfile | None) -> list[object] | None:
    """Carry a reader's saved concepts into topics.

    Concepts needed a search phrase, so the profile's topics without one are the old Discovery
    topics, which were always on. They are added back unless the reader already has that name.
    """
    if not isinstance(concepts, list):
        return None
    described = {t.name.casefold(): t.description for t in profile.topics} if profile else {}
    # Concepts had no description, so one with the profile's name borrows the profile's.
    topics: list[object] = [
        {"description": described.get(str(item.get("name", "")).casefold(), ""), **item}
        if isinstance(item, dict)
        else item
        for item in concepts
    ]
    have = {str(item.get("name", "")).casefold() for item in concepts if isinstance(item, dict)}
    if profile is not None:
        topics += [
            topic.model_dump()
            for topic in profile.topics
            if not topic.phrases and topic.name.casefold() not in have
        ]
    return topics


def _saved_preferences(domain: str) -> SavedSourcePreferences:
    revision, settings = read_preferences(domain)
    data = json.loads(settings)
    if "concepts" in data:
        legacy = data.pop("concepts")
        if "topics" not in data:
            data["topics"] = _topics_from_concepts(legacy, load_domains().get(domain))
    preferences = SourcePreferences.model_validate(data)
    return SavedSourcePreferences(
        providers=_selected_preferences(preferences.providers),
        discover=preferences.discover,
        topics=preferences.topics,
        feed_size=preferences.feed_size,
        revision=revision,
    )


def _validate_preferences(preferences: SourcePreferences) -> None:
    for provider, settings in preferences.providers.items():
        _validate_target_limits(provider, settings)
        for target in (*settings.custom, *settings.discovery):
            _custom_target(provider, target)


@router.get("/preferences", dependencies=[Depends(domain_profile)])
def source_preferences(domain: str = DEFAULT_DOMAIN) -> SavedSourcePreferences:
    return _saved_preferences(domain)


@router.post("/preferences/import", dependencies=[Depends(domain_profile)])
def import_source_preferences(
    preferences: SourcePreferences, domain: str = DEFAULT_DOMAIN
) -> SavedSourcePreferences:
    if not _saved_preferences(domain).revision:
        preferences.providers = _selected_preferences(preferences.providers)
        _validate_preferences(preferences)
        write_preferences(domain, preferences.model_dump_json(), 0)
    return _saved_preferences(domain)


@router.put("/preferences", dependencies=[Depends(domain_profile)])
def update_source_preferences(
    preferences: SavedSourcePreferences, domain: str = DEFAULT_DOMAIN
) -> SavedSourcePreferences:
    if "topics" not in preferences.model_fields_set:
        preferences.topics = _saved_preferences(domain).topics
    preferences.providers = _selected_preferences(preferences.providers)
    _validate_preferences(preferences)
    revision = write_preferences(
        domain, preferences.model_dump_json(exclude={"revision"}), preferences.revision
    )
    if revision is None:
        raise HTTPException(409, "Source settings changed in another tab or browser.")
    return preferences.model_copy(update={"revision": revision})


def _effective_topics(domain: str, profile: DomainProfile) -> list[Topic]:
    """The reader's saved topics, or the profile's own when they have never saved any."""
    saved = _saved_preferences(domain).topics
    return profile.topics if saved is None else saved


def _youtube_plan(domain: str, topics: list[Topic], sources: list[Source]) -> YouTubeSearch | None:
    if not any(source.enabled and source.name == "youtube" for source in sources):
        return None
    load_dotenv()
    if not os.getenv("YOUTUBE_API_KEY", "").strip():
        return None
    if not any(topic.enabled and topic.phrases for topic in topics):
        return None
    return YouTubeSearch(plan_queries(topics, advance_youtube_rotation(domain)))


def _ranking_context(
    domain: str, profile: DomainProfile, sources: list[Source], discovery: DiscoveryConfig
) -> RankingContext:
    # The base vocabulary names the field. The reader's topics add their own words to it.
    words = [
        *profile.quality.anchors,
        *(word for terms in discovery.topics.values() for word in terms),
    ]
    quality = profile.quality.model_copy(update={"anchors": list(dict.fromkeys(words))})
    return RankingContext.build(
        profile.lanes,
        quality,
        discovery.topics,
        seen_history(domain),
        {target.id: target.name for source in sources for target in source.targets},
        _saved_preferences(domain).feed_size,
        frozenset(target.id for source in sources for target in source.targets if target.curated),
        load_judgments(),
        learn_preferences(reaction_history(domain), discovery.topics),
        {source.name: source.weight for source in sources},
    )


def _patterns(domain: str, profile: DomainProfile, topics: list[Topic]) -> str:
    vocabulary = build_discovery(profile.name, topics, profile.arxiv_categories).topics
    return describe_preferences(learn_preferences(reaction_history(domain), vocabulary))


async def _free_requests_left() -> int | None:
    """OpenRouter's count of free requests left today. The check itself is free."""
    load_dotenv()
    key = openrouter_key()
    if not key:
        return None
    async with httpx.AsyncClient(timeout=10.0) as client:
        return free_requests_left(await fetch_key_status(key, client))


def _judge_run(
    domain: str, profile: DomainProfile, topics: list[Topic], free_left: int | None
) -> JudgeRun | None:
    """Refresh the persona, and set up judging when a free model is available."""
    load_dotenv()
    persona = refresh_persona(
        domain,
        profile.name,
        profile.persona,
        topics=topics,
        patterns=_patterns(domain, profile, topics),
    )
    key = openrouter_key()
    models = configured_models()
    if not key or not models:
        return None
    budget = request_budget(free_left, llm_requests_today())
    return JudgeRun(Gateway(key, models, budget), persona)


def _store_judging(domain: str, judge: JudgeRun) -> None:
    log_llm_calls(domain, judge.gateway.calls)
    save_judgments(judge.new)


async def _single_run() -> AsyncIterator[None]:
    # All domains spend the same daily quota. Keep the guard through logging and archiving.
    if not _RUN_LOCK.acquire(blocking=False):
        raise HTTPException(409, "A feed run is already in progress. Try again when it finishes.")
    try:
        yield
    finally:
        _RUN_LOCK.release()


async def _collect_feed(
    response: Response,
    domain: str,
    profile: DomainProfile,
    settings: dict[ManagedProvider, ProviderSettings] | None,
    discover: bool,
) -> tuple[list[ContentItem], dict[str, tuple[int, int]], YouTubeSearch | None, dict[str, object]]:
    configured = configure_sources(settings or {}, profile)
    topics = await run_in_threadpool(_effective_topics, domain, profile)
    discovery = build_discovery(profile.name, topics, profile.arxiv_categories)
    youtube = (
        await run_in_threadpool(_youtube_plan, domain, topics, configured) if discover else None
    )
    ranking = await run_in_threadpool(_ranking_context, domain, profile, configured, discovery)
    free_left = await _free_requests_left()
    judge = await run_in_threadpool(_judge_run, domain, profile, topics, free_left)
    ranking.judging = judge is not None and judge.gateway.remaining > 0
    usage = RunUsage()
    reports: dict[str, SourceReport] = {}
    record: dict[str, object] = {}
    try:
        items, coverage = await refresh_feed(
            configured,
            discovery,
            discover=discover,
            youtube_search=youtube,
            ranking=ranking,
            judge=judge,
            usage=usage,
            reports=reports,
            record=record,
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Could not fetch content from a source.",
        ) from None
    finally:
        # Requests count against the free quota even when a run fails, so always record them.
        if judge is not None:
            await run_in_threadpool(_store_judging, domain, judge)
        if usage.youtube_units:
            await run_in_threadpool(log_api_usage, "youtube", usage.youtube_units)
    if reports:
        # Both endpoints keep their original response bodies, including null for empty runs.
        header = json.dumps(
            {key: {**asdict(r), "status": r.status} for key, r in reports.items()},
            separators=(",", ":"),
        )
        if all(r.status == "failed" for r in reports.values()):
            raise HTTPException(
                502, "No sources responded successfully.", headers={"X-Source-Status": header}
            )
        response.headers["X-Source-Status"] = header
    return items, coverage, youtube, record


@router.post("/refresh", response_model=list[ContentItem], dependencies=[Depends(_single_run)])
async def refresh(
    response: Response,
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    settings: dict[ManagedProvider, ProviderSettings] | None = None,
    discover: bool | None = None,
    discover_ai: bool = False,
    domain: str = DEFAULT_DOMAIN,
) -> list[ContentItem]:
    items, coverage, _, _ = await _collect_feed(
        response, domain, profile, settings, discover_ai if discover is None else discover
    )
    if coverage:
        response.headers["X-Target-Coverage"] = json.dumps(coverage, separators=(",", ":"))
    return items


@router.post("/runs", dependencies=[Depends(_single_run)])
async def create_run(
    response: Response,
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    domain: str = DEFAULT_DOMAIN,
    settings: dict[ManagedProvider, ProviderSettings] | None = None,
    discover: bool = False,
) -> SavedRun | EmptyDiscoveryRun | None:
    items, coverage, youtube, record = await _collect_feed(
        response, domain, profile, settings, discover
    )
    evidence = None
    if youtube is not None:
        evidence = YouTubeDiscovery(**youtube.trace.model_dump(), candidates=youtube.candidates)
    if not items:
        return EmptyDiscoveryRun(youtube_discovery=evidence) if evidence else None
    funnel = record.get("funnel")
    run = await run_in_threadpool(
        save_run,
        domain,
        discover,
        coverage,
        items,
        youtube.trace if youtube else None,
        funnel if isinstance(funnel, dict) else None,
    )
    if isinstance(pool := record.get("pool"), dict):
        await run_in_threadpool(
            save_pool, domain, run.id, {**pool, "ranker_version": RANKER_VERSION}
        )
    run.youtube_discovery = evidence
    return run


@router.get("/runs", dependencies=[Depends(domain_profile)])
def run_history(domain: str = DEFAULT_DOMAIN) -> list[SavedRun]:
    return list_runs(domain)


@router.delete(
    "/runs", status_code=204, dependencies=[Depends(domain_profile), Depends(_single_run)]
)
def delete_run_history(domain: str = DEFAULT_DOMAIN) -> Response:
    clear_runs(domain)
    return Response(status_code=204)


@router.delete(
    "/memory", status_code=204, dependencies=[Depends(domain_profile), Depends(_single_run)]
)
def reset_recommendation_memory(domain: str = DEFAULT_DOMAIN) -> Response:
    reset_memory(domain)
    return Response(status_code=204)


@router.get("/saved", dependencies=[Depends(domain_profile)])
def saved_items(domain: str = DEFAULT_DOMAIN) -> list[ContentItem]:
    return list_saved_items(domain)


@router.post("/feedback", dependencies=[Depends(domain_profile)])
def item_feedback(event: Feedback, domain: str = DEFAULT_DOMAIN) -> ContentItem | None:
    try:
        return record_feedback(domain, event)
    except LookupError as error:
        raise HTTPException(404, str(error)) from None


class PersonaView(BaseModel):
    stated: str
    topics: str  # from Settings → Topics, shown here because the judge reads it with the rest
    activity: str
    default: str  # the profile's own text, restored when the reader clears theirs
    updated_at: datetime


class PersonaUpdate(BaseModel):
    # The judge reads the first 4,500 characters of the file. The topics and the activity
    # summary follow this text, so keep the reader's part short enough to leave them room.
    stated: Annotated[str, StringConstraints(max_length=MAX_STATED_CHARS)]

    @field_validator("stated")
    @classmethod
    def no_section_markers(cls, text: str) -> str:
        if any(marker in text for marker in SECTION_MARKERS):
            raise ValueError("Leave out the section headings. They are added for you.")
        return text


def _persona_view(domain: str, profile: DomainProfile, update: str | None = None) -> PersonaView:
    followed = _effective_topics(domain, profile)
    patterns = _patterns(domain, profile, followed)
    snapshot = read_persona(
        domain, profile.name, profile.persona, followed, patterns, stated=update
    )
    return PersonaView(
        stated=snapshot.stated,
        topics=snapshot.topics,
        activity=snapshot.activity,
        default=profile.persona.strip(),
        updated_at=snapshot.updated_at,
    )


@router.get("/persona")
def persona(
    profile: Annotated[DomainProfile, Depends(domain_profile)], domain: str = DEFAULT_DOMAIN
) -> PersonaView:
    return _persona_view(domain, profile)


@router.put("/persona")
def update_persona(
    update: PersonaUpdate,
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    domain: str = DEFAULT_DOMAIN,
) -> PersonaView:
    return _persona_view(domain, profile, update.stated)


@router.get("/ratings", dependencies=[Depends(domain_profile)])
def ratings(domain: str = DEFAULT_DOMAIN) -> list[RatedItem]:
    return list_ratings(domain)


@router.post("/ratings", status_code=204, dependencies=[Depends(domain_profile)])
def rate_item(rating: Rating, domain: str = DEFAULT_DOMAIN) -> Response:
    try:
        record_rating(domain, rating)
    except LookupError as error:
        raise HTTPException(404, str(error)) from None
    return Response(status_code=204)

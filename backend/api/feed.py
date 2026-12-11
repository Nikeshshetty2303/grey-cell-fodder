import json
import os
import re
from typing import Annotated, Literal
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
)
from starlette.concurrency import run_in_threadpool

from ..config.domains import DEFAULT_DOMAIN, DomainProfile, YouTubeConcepts, load_domains
from ..model.content import ContentItem
from ..model.sources import USER_TARGET_PREFIX, Source, SourceTarget, TargetKind
from ..model.youtube_discovery import YouTubeDiscovery, YouTubeSearch
from ..pipeline.lanes import RankingContext
from ..pipeline.refresh import load_sources, refresh_feed
from ..pipeline.youtube_discovery import plan_queries
from ..sources.blogs import blog_feed_url
from ..sources.github import REPOSITORY
from ..sources.substack import (
    SubstackPublication,
    fetch_profile_publications,
    publication_feed_url,
)
from ..sources.tavily import tavily_api_key, tavily_search_enabled
from ..storage.feedback import Feedback, list_saved_items, record_feedback
from ..storage.ratings import RatedItem, Rating, list_ratings, record_rating
from ..storage.run_history import SavedRun, clear_runs, list_runs, save_run
from ..storage.seen import seen_history
from ..storage.source_preferences import (
    advance_youtube_rotation,
    read_preferences,
    write_preferences,
)

router = APIRouter()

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
    display_limit: PositiveInt | None = None
    defaults: dict[str, bool] = Field(default_factory=dict)
    custom: list[CustomTarget] = Field(default_factory=list, max_length=50)
    discovery: list[CustomTarget] = Field(default_factory=list, max_length=25)

    @field_validator("custom", "discovery")
    @classmethod
    def unique_ids(cls, targets: list[CustomTarget]) -> list[CustomTarget]:
        if len({target.id for target in targets}) != len(targets):
            raise ValueError("Duplicate custom target ID")
        return targets


class SourcePreferences(BaseModel):
    providers: dict[ManagedProvider, ProviderSettings] = Field(default_factory=dict)
    discover: bool = False
    concepts: YouTubeConcepts | None = None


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
        if preferences.display_limit is not None:
            source.display_limit = preferences.display_limit
        for default in source.targets:
            default.enabled = preferences.defaults.get(default.id, default.enabled)
        source.targets.extend(_custom_target(provider, custom) for custom in preferences.custom)
    return configured


def _saved_preferences(domain: str) -> SavedSourcePreferences:
    revision, settings = read_preferences(domain)
    preferences = SourcePreferences.model_validate_json(settings)
    return SavedSourcePreferences(
        providers=_selected_preferences(preferences.providers),
        discover=preferences.discover,
        concepts=preferences.concepts,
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
    if "concepts" not in preferences.model_fields_set:
        preferences.concepts = _saved_preferences(domain).concepts
    preferences.providers = _selected_preferences(preferences.providers)
    _validate_preferences(preferences)
    revision = write_preferences(
        domain, preferences.model_dump_json(exclude={"revision"}), preferences.revision
    )
    if revision is None:
        raise HTTPException(409, "Source settings changed in another tab or browser.")
    return preferences.model_copy(update={"revision": revision})


def _youtube_plan(
    domain: str, profile: DomainProfile, sources: list[Source]
) -> YouTubeSearch | None:
    if not any(source.enabled and source.name == "youtube" for source in sources):
        return None
    load_dotenv()
    if not os.getenv("YOUTUBE_API_KEY", "").strip():
        return None
    saved = _saved_preferences(domain).concepts
    concepts = profile.youtube_concepts if saved is None else saved
    if not any(concept.enabled for concept in concepts):
        return None
    return YouTubeSearch(plan_queries(concepts, advance_youtube_rotation(domain)))


def _ranking_context(domain: str, profile: DomainProfile, sources: list[Source]) -> RankingContext:
    saved = _saved_preferences(domain).concepts
    topics = dict(profile.discovery.topics)
    for concept in profile.youtube_concepts if saved is None else saved:
        if concept.enabled:
            topics[concept.name] = [concept.name, *concept.terms]
    return RankingContext.build(
        profile.lanes,
        profile.quality,
        topics,
        seen_history(domain),
        {target.id: target.name for source in sources for target in source.targets},
        sum(source.display_limit or 10 for source in sources if source.enabled) or 10,
        frozenset(target.id for source in sources for target in source.targets if target.curated),
    )


async def _collect_feed(
    domain: str,
    profile: DomainProfile,
    settings: dict[ManagedProvider, ProviderSettings] | None,
    discover: bool,
) -> tuple[list[ContentItem], dict[str, tuple[int, int]], YouTubeSearch | None]:
    configured = configure_sources(settings or {}, profile)
    youtube = (
        await run_in_threadpool(_youtube_plan, domain, profile, configured) if discover else None
    )
    ranking = await run_in_threadpool(_ranking_context, domain, profile, configured)
    try:
        items, coverage = await refresh_feed(
            configured,
            profile.discovery,
            discover=discover,
            youtube_search=youtube,
            ranking=ranking,
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Could not fetch content from a source.",
        ) from None
    return items, coverage, youtube


@router.post("/refresh", response_model=list[ContentItem])
async def refresh(
    response: Response,
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    settings: dict[ManagedProvider, ProviderSettings] | None = None,
    discover: bool | None = None,
    discover_ai: bool = False,
    domain: str = DEFAULT_DOMAIN,
) -> list[ContentItem]:
    items, coverage, _ = await _collect_feed(
        domain, profile, settings, discover_ai if discover is None else discover
    )
    if coverage:
        response.headers["X-Target-Coverage"] = json.dumps(coverage, separators=(",", ":"))
    return items


@router.post("/runs")
async def create_run(
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    domain: str = DEFAULT_DOMAIN,
    settings: dict[ManagedProvider, ProviderSettings] | None = None,
    discover: bool = False,
) -> SavedRun | EmptyDiscoveryRun | None:
    items, coverage, youtube = await _collect_feed(domain, profile, settings, discover)
    evidence = None
    if youtube is not None:
        evidence = YouTubeDiscovery(**youtube.trace.model_dump(), candidates=youtube.candidates)
    if not items:
        return EmptyDiscoveryRun(youtube_discovery=evidence) if evidence else None
    run = await run_in_threadpool(
        save_run, domain, discover, coverage, items, youtube.trace if youtube else None
    )
    run.youtube_discovery = evidence
    return run


@router.get("/runs", dependencies=[Depends(domain_profile)])
def run_history(domain: str = DEFAULT_DOMAIN) -> list[SavedRun]:
    return list_runs(domain)


@router.delete("/runs", status_code=204, dependencies=[Depends(domain_profile)])
def delete_run_history(domain: str = DEFAULT_DOMAIN) -> Response:
    clear_runs(domain)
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

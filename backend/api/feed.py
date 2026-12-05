import json
import re
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, PositiveInt, StringConstraints, field_validator

from ..config.domains import DEFAULT_DOMAIN, DomainProfile, load_domains
from ..model.content import ContentItem
from ..model.sources import USER_TARGET_PREFIX, Source, SourceTarget, TargetKind
from ..pipeline.refresh import load_sources, refresh_feed
from ..sources.substack import (
    SubstackPublication,
    fetch_profile_publications,
    publication_feed_url,
)

router = APIRouter()

ManagedProvider = Literal["youtube", "arxiv", "substack", "hacker_news"]
TARGET_KINDS: dict[str, TargetKind] = {
    "youtube": "channel",
    "arxiv": "search",
    "substack": "feed",
    "hacker_news": "search",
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
    custom: list[CustomTarget] = Field(default_factory=list, max_length=25)
    discovery: list[CustomTarget] = Field(default_factory=list, max_length=25)

    @field_validator("custom", "discovery")
    @classmethod
    def unique_ids(cls, targets: list[CustomTarget]) -> list[CustomTarget]:
        if len({target.id for target in targets}) != len(targets):
            raise ValueError("Duplicate custom target ID")
        return targets


@router.get("/domains", response_model=dict[str, DomainProfile])
def domains() -> dict[str, DomainProfile]:
    return load_domains()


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
    return SourceTarget(
        id=f"{USER_TARGET_PREFIX}{custom.id}",
        name=custom.name,
        kind=TARGET_KINDS[provider],
        target=address,
        enabled=custom.enabled,
    )


def configure_sources(
    settings: dict[ManagedProvider, ProviderSettings], profile: DomainProfile | None = None
) -> list[Source]:
    configured = load_sources(profile)
    by_provider = {source.name: source for source in configured}
    for provider, preferences in settings.items():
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


@router.post("/refresh", response_model=list[ContentItem])
async def refresh(
    response: Response,
    profile: Annotated[DomainProfile, Depends(domain_profile)],
    settings: dict[ManagedProvider, ProviderSettings] | None = None,
    discover: bool | None = None,
    discover_ai: bool = False,
) -> list[ContentItem]:
    configured = configure_sources(settings or {}, profile)
    enabled = discover_ai if discover is None else discover
    substack = (settings or {}).get("substack")
    publications = (
        [_custom_target("substack", custom) for custom in substack.discovery if custom.enabled]
        if enabled and substack and substack.enabled is not False
        else []
    )
    try:
        items, coverage = await refresh_feed(
            configured, profile.discovery, discover=enabled, substack_publications=publications
        )
    except httpx.HTTPError:
        raise HTTPException(
            status_code=502,
            detail="Could not fetch content from a source.",
        ) from None
    if coverage:
        response.headers["X-Target-Coverage"] = json.dumps(coverage, separators=(",", ":"))
    return items

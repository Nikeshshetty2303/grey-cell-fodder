import asyncio
import os
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Any

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from ..llm.gateway import daily_request_cap, fetch_key_status, openrouter_key
from ..model.usage import UsageCard, UsageStatus
from ..sources.tavily import fetch_usage, tavily_api_key, tavily_search_enabled
from ..sources.youtube import DAILY_QUOTA
from ..storage.judgments import llm_failures_today, llm_requests_today
from ..storage.usage import pacific_day, units_since

router = APIRouter()

# Opening Settings should not hit the providers every time.
CACHE_SECONDS = 60
WARN_AT = 0.8
_cache: dict[str, tuple[float, list[UsageCard]]] = {}


def _status(used: int | None, limit: int | None) -> UsageStatus:
    if used is not None and limit and used / limit >= WARN_AT:
        return "warn"
    return "ok"


def _next_utc_midnight(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


async def _nothing() -> None:
    return None


def _openrouter(key: str, status: dict[str, Any] | None, now: datetime) -> UsageCard:
    card = UsageCard(service="openrouter", label="OpenRouter free models", status="unavailable")
    if not key:
        return card.model_copy(update={"note": "No OPENROUTER_KEY in .env, so the judge is off."})
    if status is None:
        return card.model_copy(update={"note": "Could not reach OpenRouter just now."})
    free = status.get("free_model_daily_requests") or {}
    used, limit = free.get("used"), free.get("limit")
    budget = status.get("effective_budget") or {}
    note = "Free tier." if status.get("is_free_tier") else "This key has paid credits."
    if budget.get("limit_usd") is not None:
        note += (
            f" Spend ${float(budget.get('spend_usd') or 0):.2f} of"
            f" ${float(budget['limit_usd']):.0f} {budget.get('reset_interval', '')} cap."
        )
    return card.model_copy(
        update={
            "status": _status(used, limit),
            "used": used,
            "limit": limit,
            "unit": "free requests today, across everything using this key",
            "resets_at": _next_utc_midnight(now),
            "note": note,
        }
    )


def _judge(key: str, used: int, failed: int, now: datetime) -> UsageCard:
    cap = daily_request_cap()
    if not key:
        return UsageCard(
            service="judge", label="Judge budget", status="unavailable", note="The judge is off."
        )
    note = "This app's own daily cap, below the provider's limit."
    if failed:
        note += f" {failed} failed today; failed requests count too."
    return UsageCard(
        service="judge",
        label="Judge budget",
        status=_status(used, cap),
        used=used,
        limit=cap,
        unit="requests today",
        resets_at=_next_utc_midnight(now),
        note=note,
    )


def _tavily(key: str | None, data: dict[str, Any] | None) -> UsageCard:
    card = UsageCard(service="tavily", label="Tavily search", status="unavailable")
    if not key:
        return card.model_copy(update={"note": "No TAVILY_API_KEY in .env."})
    if data is None:
        return card.model_copy(update={"note": "Could not reach Tavily just now."})
    account = data.get("account") or {}
    used, limit = account.get("plan_usage"), account.get("plan_limit")
    note = f"{account.get('current_plan', 'Unknown')} plan. Resets with the billing period."
    if not tavily_search_enabled():
        note += " Search is switched off in .env."
    return card.model_copy(
        update={
            "status": _status(used, limit),
            "used": used,
            "limit": limit,
            "unit": "credits this plan period",
            "note": note,
        }
    )


def _youtube(units: int, resets_at: datetime) -> UsageCard:
    if not os.getenv("YOUTUBE_API_KEY", "").strip():
        return UsageCard(
            service="youtube",
            label="YouTube Data API",
            status="unavailable",
            note="No YOUTUBE_API_KEY in .env.",
        )
    return UsageCard(
        service="youtube",
        label="YouTube Data API",
        status=_status(units, DAILY_QUOTA),
        used=units,
        limit=DAILY_QUOTA,
        unit="quota units today",
        resets_at=resets_at,
        estimated=True,
        note="Google does not report quota for API keys, so this counts the app's own requests:"
        " 100 units per search, 1 per other call.",
    )


KEYLESS = UsageCard(
    service="keyless",
    label="Hugging Face, arXiv, Hacker News, GitHub, blogs",
    status="untracked",
    note="No key and no quota. The app keeps arXiv's one request every 3 seconds.",
)


@router.get("", response_model=list[UsageCard])
async def usage(refresh: bool = False) -> list[UsageCard]:
    cached = _cache.get("cards")
    if cached and not refresh and monotonic() - cached[0] < CACHE_SECONDS:
        return cached[1]
    load_dotenv()
    now = datetime.now(UTC)
    key, search_key = openrouter_key(), tavily_api_key()
    async with httpx.AsyncClient(timeout=10.0) as client:
        status, tavily = await asyncio.gather(
            fetch_key_status(key, client) if key else _nothing(),
            fetch_usage(search_key, client) if search_key else _nothing(),
        )
    used, failed = await asyncio.gather(
        run_in_threadpool(llm_requests_today), run_in_threadpool(llm_failures_today)
    )
    day_start, day_end = pacific_day(now)
    units = await run_in_threadpool(units_since, "youtube", day_start)
    cards = [
        _openrouter(key, status, now),
        _judge(key, used, failed, now),
        _tavily(search_key, tavily),
        _youtube(units, day_end),
        KEYLESS,
    ]
    _cache["cards"] = (monotonic(), cards)
    return cards

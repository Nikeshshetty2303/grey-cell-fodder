import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)

API_URL = "https://openrouter.ai/api/v1/chat/completions"
FREE_ROUTER = "openrouter/free"  # OpenRouter picks an available free model
DEFAULT_MODELS = ("meta/muse-ember-1.1:free", "nvidia/nemotron-3.5-super-vl:free", FREE_ROUTER)
KEY_URL = "https://openrouter.ai/api/v1/key"
RUN_REQUESTS = 12
# When OpenRouter cannot say how many free requests are left, the day's quota may be nearly
# gone, so a run spends only a few.
UNKNOWN_QUOTA_REQUESTS = 3


def daily_request_cap() -> int | None:
    """An optional cap of the reader's own, to keep some of a shared key's quota for other use.

    Without it, OpenRouter's own free limit is the daily budget.
    """
    raw = os.getenv("LLM_DAILY_REQUESTS", "").strip()
    return int(raw) if raw else None


def run_request_cap() -> int:
    return int(os.getenv("LLM_RUN_REQUESTS") or RUN_REQUESTS)


def openrouter_key() -> str:
    return (os.getenv("OPENROUTER_KEY") or os.getenv("OPENROUTER_API_KEY") or "").strip()


async def fetch_key_status(api_key: str, client: httpx.AsyncClient) -> dict[str, Any] | None:
    """The key's limits and usage. This call is free and does not count as a request."""
    try:
        response = await client.get(KEY_URL, headers={"Authorization": f"Bearer {api_key}"})
        response.raise_for_status()
        data = response.json().get("data")
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    return data if isinstance(data, dict) else None


def free_requests_left(status: dict[str, Any] | None) -> int | None:
    """Free requests the key has left today, from `fetch_key_status`, or None when unknown."""
    free = (status or {}).get("free_model_daily_requests")
    if not isinstance(free, dict):
        return None
    remaining, used, limit = free.get("remaining"), free.get("used"), free.get("limit")
    if isinstance(remaining, int):
        return max(0, remaining)
    if isinstance(used, int) and isinstance(limit, int):
        return max(0, limit - used)
    return None


def request_budget(free_left: int | None, used_today: int) -> int:
    """Requests one run may make: what OpenRouter has left, the run cap, and the reader's own
    daily cap when one is set."""
    limits = [run_request_cap(), UNKNOWN_QUOTA_REQUESTS if free_left is None else free_left]
    if (cap := daily_request_cap()) is not None:
        limits.append(cap - used_today)
    return max(0, min(limits))


def is_free(model: str) -> bool:
    """Only zero-cost models may be called. A paid model would bill the reader's key."""
    return model.endswith(":free") or model == FREE_ROUTER


def configured_models() -> list[str]:
    raw = os.getenv("LLM_MODELS", "")
    models = [m.strip() for m in raw.split(",") if m.strip()] or list(DEFAULT_MODELS)
    refused = [m for m in models if not is_free(m)]
    if refused:
        logger.warning("Ignoring models that are not free: %s", ", ".join(refused))
    return [m for m in models if is_free(m)]


@dataclass
class LLMCall:
    at: datetime
    model: str
    purpose: str
    ok: bool
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None


def parse_json_object(text: str) -> dict[str, Any] | None:
    """The outermost JSON object in a reply, tolerating code fences or stray prose."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        value = json.loads(match.group(0))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


@dataclass
class Gateway:
    """Sends JSON requests to free models, falling back across them within a request budget.

    Every attempt counts against the budget, because the provider's free tier counts requests,
    including failed ones.
    """

    api_key: str
    models: list[str]
    budget: int
    calls: list[LLMCall] = field(default_factory=list)

    @property
    def remaining(self) -> int:
        return max(0, self.budget - len(self.calls))

    async def complete_json(
        self,
        client: httpx.AsyncClient,
        system: str,
        user: str,
        *,
        purpose: str,
        max_tokens: int,
    ) -> tuple[dict[str, Any], str] | None:
        """The parsed reply and the model that produced it, or None when every model failed."""
        for model in self.models:
            if not is_free(model):
                continue
            if self.remaining == 0:
                return None
            call = LLMCall(at=datetime.now(UTC), model=model, purpose=purpose, ok=False)
            self.calls.append(call)
            try:
                response = await client.post(
                    API_URL,
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "X-Title": "Grey Cell Fodder",
                    },
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": system},
                            {"role": "user", "content": user},
                        ],
                        "response_format": {"type": "json_object"},
                        "temperature": 0.1,
                        "max_tokens": max_tokens,
                        # Reasoning models otherwise spend the token budget before answering.
                        "reasoning": {"effort": "low", "exclude": True},
                    },
                    timeout=90.0,
                )
                body = response.json()
            except (httpx.HTTPError, ValueError) as error:
                call.error = type(error).__name__
                continue
            if response.status_code != 200 or not isinstance(body, dict):
                call.error = f"HTTP {response.status_code}"
                continue
            usage = body.get("usage") or {}
            call.prompt_tokens = int(usage.get("prompt_tokens") or 0)
            call.completion_tokens = int(usage.get("completion_tokens") or 0)
            call.model = str(body.get("model") or model)
            try:
                text = body["choices"][0]["message"]["content"] or ""
            except (KeyError, IndexError, TypeError):
                call.error = "No reply"
                continue
            parsed = parse_json_object(text)
            if parsed is None:
                call.error = "Unreadable JSON"
                continue
            call.ok = True
            return parsed, call.model
        return None

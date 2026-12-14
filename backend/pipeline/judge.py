import asyncio
import html
import re
from dataclasses import dataclass, field

import httpx
from pydantic import ValidationError

from ..llm.gateway import Gateway
from ..model.content import ContentItem
from ..model.judgment import PERSONA_CHARS, Judgment

# The free tier counts requests, not tokens, so larger groups read more items a day.
BATCH_SIZE = 20
MAX_CONCURRENT = 3
# A run should not wait on a slow free model. Unjudged items fall back to the heuristics and
# are judged on a later run.
TIME_BUDGET_SECONDS = 75
# Free models spend hidden reasoning tokens before answering. A tight limit on a small batch
# cut the JSON off mid-reply, so every request gets at least this much room.
MIN_REPLY_TOKENS = 1500
TOKENS_PER_ITEM = 200
TEXT_CHARS = 1200
TRANSCRIPT_CHARS = 2500

SYSTEM = "You rate feed items for one reader. Reply with JSON only, no prose."
RUBRIC = """Rate each item for this reader, using its evidence. For each item return:
- id: the item's id as given
- fit: 0-5, how well it matches the reader's interests and level
- depth: "intro", "practitioner", or "advanced"
- substance: 0-5, concrete techniques, data, code, or findings, versus opinion or promotion
- hype: 0-5, how much the title or text oversells
- vendor_pitch: true if it mainly sells a product, service, or event
- format: "tutorial", "talk", "paper", "news", "release", "opinion", "promo", or "other"
- why: one sentence of at most 20 words telling the reader why to read it or skip it
Judge the content, not its popularity. Return {"items": [...]} in the order given."""


@dataclass
class JudgeRun:
    """What one run needs to judge items, and what it judged."""

    gateway: Gateway
    persona: str
    new: dict[tuple[str, str], Judgment] = field(default_factory=dict)


def _plain(text: str | None) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", text or "")
    return " ".join(html.unescape(without_tags).split())


def _substance(body: str | None) -> str | None:
    """Cheap hints a judge can trust: length, code, and links to papers or repositories."""
    if not body:
        return None
    words = len(_plain(body).split())
    code = body.count("<pre")
    papers = len(re.findall(r"arxiv\.org/(?:abs|pdf)/", body))
    repos = len(re.findall(r"github\.com/[\w.-]+/[\w.-]+", body))
    return f"{words} words, {code} code blocks, {papers} paper links, {repos} repository links"


def evidence(item: ContentItem, transcript: str | None) -> str:
    signals = item.signals
    lines = [f"title: {item.title}", f"source: {item.provider}", f"type: {item.content_type}"]
    if signals and signals.author:
        followers = f", {signals.subscribers:,} subscribers" if signals.subscribers else ""
        lines.append(f"channel: {signals.author}{followers}")
    if signals and signals.duration_seconds:
        lines.append(f"length: {round(signals.duration_seconds / 60)} min")
    if stats := _substance(item.body):
        lines.append(f"text: {stats}")
    if transcript:
        lines.append(f"transcript start: {transcript[:TRANSCRIPT_CHARS]}")
    else:
        text = _plain(item.body) or _plain(item.snippet)
        if text:
            lines.append(f"text: {text[:TEXT_CHARS]}")
    return "\n".join(lines)


async def _judge_batch(
    batch: list[ContentItem],
    persona: str,
    gateway: Gateway,
    client: httpx.AsyncClient,
    transcripts: dict[str, str],
) -> dict[tuple[str, str], Judgment]:
    listing = "\n\n".join(
        f"[item {index}]\n{evidence(item, transcripts.get(item.external_id))}"
        for index, item in enumerate(batch, start=1)
    )
    user = f"Reader persona:\n{persona[:PERSONA_CHARS]}\n\n{RUBRIC}\n\nItems:\n\n{listing}"
    reply = await gateway.complete_json(
        client,
        SYSTEM,
        user,
        purpose="judge",
        max_tokens=max(MIN_REPLY_TOKENS, TOKENS_PER_ITEM * len(batch) + 300),
    )
    if reply is None:
        return {}
    data, model = reply
    entries = data.get("items")
    if not isinstance(entries, list):
        return {}
    # Only the one-based IDs printed in this batch can identify an item.
    by_id = {str(index): item for index, item in enumerate(batch, start=1)}
    seen: set[str] = set()
    found: dict[tuple[str, str], Judgment] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        index = str(entry.get("id")).strip().removeprefix("item ").strip()
        item = by_id.get(index)
        if item is None:
            continue
        key = (item.provider, item.external_id)
        # Conflicting replies make even the first verdict unsafe to cache.
        if index in seen:
            found.pop(key, None)
            continue
        seen.add(index)
        try:
            found[key] = Judgment.model_validate({**entry, "model": model})
        except ValidationError:
            continue
    return found


async def judge_items(
    items: list[ContentItem],
    persona: str,
    gateway: Gateway,
    client: httpx.AsyncClient,
    transcripts: dict[str, str],
) -> dict[tuple[str, str], Judgment]:
    """Judge items in batches, stopping at the request budget or the time budget."""
    batches = [items[i : i + BATCH_SIZE] for i in range(0, len(items), BATCH_SIZE)]
    batches = batches[: gateway.remaining]
    limit = asyncio.Semaphore(MAX_CONCURRENT)

    async def run(batch: list[ContentItem]) -> dict[tuple[str, str], Judgment]:
        async with limit:
            return await _judge_batch(batch, persona, gateway, client, transcripts)

    tasks = [asyncio.create_task(run(batch)) for batch in batches]
    if not tasks:
        return {}
    try:
        done, _ = await asyncio.wait(tasks, timeout=TIME_BUDGET_SECONDS)
    finally:
        # A cancelled run must not keep dispatching batches after its calls are logged.
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    found: dict[tuple[str, str], Judgment] = {}
    for task in done:
        if not task.cancelled() and task.exception() is None:
            found.update(task.result())
    return found

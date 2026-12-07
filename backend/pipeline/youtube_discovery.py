import asyncio
from collections.abc import Awaitable, Callable
from itertools import zip_longest

import httpx
from pydantic import ValidationError

from ..config.domains import YouTubeConcept
from ..model.content import ContentItem
from ..model.sources import SourceTarget, YouTubeSearchOrder
from ..model.youtube_discovery import YouTubeCandidate, YouTubeQuery, YouTubeSearch

SEARCH_BUDGET = 3
CANDIDATES_PER_QUERY = 15


def plan_queries(concepts: list[YouTubeConcept], offset: int) -> list[YouTubeQuery]:
    active = [concept for concept in concepts if concept.enabled]
    if not active:
        return []
    queries: dict[tuple[str, YouTubeSearchOrder], YouTubeQuery] = {}
    primary: dict[tuple[str, YouTubeSearchOrder], str] = {}
    # Interleave phrase positions so every concept gets its first phrase considered.
    for round_of_phrases in zip_longest(*(concept.phrases for concept in active)):
        for concept, phrase in zip(active, round_of_phrases, strict=True):
            if phrase is None:
                continue
            key = (" ".join(phrase.casefold().split()), concept.search_order)
            if key not in queries:
                queries[key] = YouTubeQuery(
                    phrase=phrase, concepts=[], search_order=concept.search_order
                )
                primary[key] = concept.name
            if concept.name not in queries[key].concepts:
                queries[key].concepts.append(concept.name)

    keys = list(queries)
    start = offset % len(keys)
    rotated = keys[start:] + keys[:start]
    selected: list[tuple[str, YouTubeSearchOrder]] = []
    represented: set[str] = set()
    for key in rotated:
        if primary[key] not in represented:
            selected.append(key)
            represented.add(primary[key])
    selected.extend(key for key in rotated if key not in selected)
    return [queries[key] for key in selected[:SEARCH_BUDGET]]


async def collect_candidates(
    plan: YouTubeSearch,
    fetcher: Callable[[SourceTarget, httpx.AsyncClient], Awaitable[list[ContentItem]]],
    client: httpx.AsyncClient,
) -> dict[str, tuple[ContentItem, YouTubeCandidate]]:
    async def fetch(query: YouTubeQuery) -> list[ContentItem]:
        target = SourceTarget(
            id="discovery",
            kind="search",
            target=query.phrase,
            name=query.concepts[0],
            fetch_limit=CANDIDATES_PER_QUERY,
            youtube_search_order=query.search_order,
        )
        try:
            items = await fetcher(target, client)
        except (httpx.HTTPError, ValidationError, RuntimeError, ValueError, KeyError, TypeError):
            query.status = "failed"
            return []
        query.result_count = len(items)
        return items

    batches = await asyncio.gather(*(fetch(query) for query in plan.trace.queries))
    candidates: dict[str, tuple[ContentItem, YouTubeCandidate]] = {}
    # Every search supplies its own ordering. Give each query a turn at each result position.
    for results_at_position in zip_longest(*batches):
        for query, item in zip(plan.trace.queries, results_at_position, strict=True):
            if item is None:
                continue
            if item.external_id not in candidates:
                candidates[item.external_id] = (
                    item,
                    YouTubeCandidate(title=item.title, url=str(item.url), queries=[], concepts=[]),
                )
            _, evidence = candidates[item.external_id]
            if query.phrase not in evidence.queries:
                evidence.queries.append(query.phrase)
            evidence.concepts.extend(
                concept for concept in query.concepts if concept not in evidence.concepts
            )
    plan.trace.unique_candidates = len(candidates)
    plan.candidates = [evidence for _, evidence in candidates.values()]
    return candidates

import re
from bisect import bisect_left, bisect_right
from collections.abc import Hashable, Iterable
from functools import lru_cache

from ..model.history import SeenInfo
from .ranking import matching_topics

# One matching pattern is a nudge; two is a headline written for clicks.
HYPE_PER_MATCH = 0.35


def term_matches(text: str, terms: Iterable[str]) -> set[str]:
    """The distinct terms that appear as whole words or phrases in the text."""
    return matching_topics(text, {term: [term] for term in terms})


@lru_cache(maxsize=32)
def _compile(patterns: tuple[str, ...]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)


def hype_score(title: str, patterns: Iterable[str]) -> float:
    hits = sum(1 for pattern in _compile(tuple(patterns)) if pattern.search(title))
    return min(1.0, hits * HYPE_PER_MATCH)


def percentiles[K: Hashable](values: dict[K, float]) -> dict[K, float]:
    """Mid-rank percentile of each value among all values, from 0 to 1. Ties share a rank."""
    ordered = sorted(values.values())
    if len(ordered) < 2:
        return dict.fromkeys(values, 0.5)
    result = {}
    for key, value in values.items():
        below = bisect_left(ordered, value)
        equal = bisect_right(ordered, value) - below
        result[key] = (below + (equal - 1) / 2) / (len(ordered) - 1)
    return result


def repeat_penalty(info: SeenInfo | None, max_views: int) -> float | None:
    """Penalty from 0 to 1 for an item shown before, or None when it should not return."""
    if info is None:
        return 0.0
    if info.consumed or info.shown >= max_views:
        return None
    return info.shown / max_views

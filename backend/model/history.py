import re
from dataclasses import dataclass
from typing import Literal

from .content import ContentItem

_ARXIV_ID = re.compile(
    r"(?:^|/|arxiv:)([0-9]{4}\.[0-9]{4,5})(?:v[0-9]+)?(?:\.pdf)?/?$", re.IGNORECASE
)


def history_key(provider: str, external_id: str, url: str) -> tuple[str, str]:
    """Share repeat history across paper versions without changing archived item IDs."""
    if provider in ("arxiv", "hf_papers"):
        for value in (external_id, url):
            match = _ARXIV_ID.search(value.split("?", 1)[0].split("#", 1)[0])
            if match:
                return "arxiv", match[1]
    return provider, external_id


# A rating's verdict or skip reason, or the save or open that stood in for one.
ReactionKind = Literal[
    "up",
    "down",
    "off_topic",
    "clickbait",
    "slop",
    "seen_it",
    "too_basic",
    "too_advanced",
    "save",
    "open",
]


@dataclass(frozen=True)
class Reaction:
    """The strongest thing the reader did with one item."""

    item: ContentItem
    kind: ReactionKind


@dataclass(frozen=True)
class SeenInfo:
    """What the reader has already done with an item in one domain."""

    shown: int = 0  # days (UTC) with a run that included the item, so reruns count once
    consumed: bool = False  # opened, saved, or rated, so there is no need to show it again

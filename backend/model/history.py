from dataclasses import dataclass
from typing import Literal

from .content import ContentItem

# A rating's verdict or skip reason, or the save or open that stood in for one.
ReactionKind = Literal[
    "up", "down", "off_topic", "clickbait", "seen_it", "too_basic", "too_advanced", "save", "open"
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

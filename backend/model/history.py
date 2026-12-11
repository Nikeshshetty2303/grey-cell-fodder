from dataclasses import dataclass


@dataclass(frozen=True)
class SeenInfo:
    """What the reader has already done with an item in one domain."""

    shown: int = 0  # earlier runs that included the item
    consumed: bool = False  # opened, saved, or rated, so there is no need to show it again

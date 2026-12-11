from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


@dataclass
class RunUsage:
    """Quota one run spent on services that cannot report it themselves."""

    youtube_units: int = 0


UsageStatus = Literal["ok", "warn", "unavailable", "untracked"]


class UsageCard(BaseModel):
    service: str
    label: str
    status: UsageStatus
    used: int | None = None
    limit: int | None = None
    unit: str = ""
    resets_at: datetime | None = None
    estimated: bool = False  # counted by this app rather than reported by the service
    note: str = ""

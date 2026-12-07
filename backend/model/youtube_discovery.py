from typing import Literal

from pydantic import BaseModel, Field

from .sources import YouTubeSearchOrder


class YouTubeQuery(BaseModel):
    phrase: str
    concepts: list[str]
    search_order: YouTubeSearchOrder = "viewCount"  # Runs before this field always used view count.
    result_count: int = 0
    status: Literal["ok", "failed"] = "ok"


class YouTubeCandidate(BaseModel):
    title: str
    url: str
    queries: list[str]
    concepts: list[str]
    from_selected_channel: bool = False
    shown: bool = False


class YouTubeTrace(BaseModel):
    queries: list[YouTubeQuery]
    unique_candidates: int = 0
    selected_overlap: int = 0


class YouTubeSearch:
    def __init__(self, queries: list[YouTubeQuery]) -> None:
        self.trace = YouTubeTrace(queries=queries)
        self.candidates: list[YouTubeCandidate] = []


class YouTubeDiscovery(YouTubeTrace):
    # Candidate metadata is returned for the live comparison only.
    candidates: list[YouTubeCandidate] = Field(default_factory=list)

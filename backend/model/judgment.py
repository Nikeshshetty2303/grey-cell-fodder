from typing import Literal

from pydantic import BaseModel, Field

# Bump when the rubric or its scale changes, so cached judgments are redone.
RUBRIC_VERSION = "judge-v1"
# How much of the persona the judge reads. The persona file is kept within it.
PERSONA_CHARS = 4500

Depth = Literal["intro", "practitioner", "advanced"]
Format = Literal["tutorial", "talk", "paper", "news", "release", "opinion", "promo", "other"]


class Judgment(BaseModel):
    """An LLM's reading of one item against the reader's persona."""

    fit: int = Field(ge=0, le=5)  # match with the reader's interests
    depth: Depth
    substance: int = Field(ge=0, le=5)  # concrete techniques, data, code, or findings
    hype: int = Field(ge=0, le=5)
    vendor_pitch: bool  # mainly selling a product or service
    format: Format
    why: str = Field(max_length=240)  # one sentence for the reader
    model: str = ""

from datetime import UTC, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, PositiveInt, model_validator

from ..model.content import ContentItem
from ..model.sources import Provider
from .db import database
from .feedback import resolve_item

RatingReason = Literal["off_topic", "clickbait", "slop", "seen_it", "too_basic", "too_advanced"]


class Rating(BaseModel):
    id: UUID
    item: ContentItem
    run_id: str | None = Field(default=None, max_length=36)
    position: PositiveInt
    verdict: Literal["up", "down"]
    reason: RatingReason | None = None

    @model_validator(mode="after")
    def reason_needs_a_downvote(self) -> Self:
        if self.reason and self.verdict != "down":
            raise ValueError("Only a downvote has a reason.")
        return self


class RatedItem(BaseModel):
    provider: Provider
    external_id: str
    verdict: Literal["up", "down"]
    reason: RatingReason | None = None


def record_rating(domain: str, rating: Rating) -> None:
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM feed_ratings WHERE id = ? AND domain = ?", (str(rating.id), domain)
        ).fetchone():
            return
        resolved = resolve_item(db, domain, rating.item, "feed", rating.run_id)
        if resolved is None:
            raise LookupError("This item is no longer available in the selected run.")
        _, version_id, run_id, ranker = resolved
        lane = db.execute(
            """SELECT ri.lane FROM feed_run_items ri
               JOIN feed_runs r ON r.sequence = ri.run_sequence
               WHERE r.domain = ? AND r.id = ? AND ri.version_id = ?""",
            (domain, run_id, version_id),
        ).fetchone()
        db.execute(
            """INSERT INTO feed_ratings
               (id, domain, verdict, reason, version_id, run_id, position,
                lane, ranker_version, at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(rating.id),
                domain,
                rating.verdict,
                rating.reason,
                version_id,
                run_id,
                rating.position,
                lane["lane"] if lane else None,
                ranker,
                datetime.now(UTC).isoformat(),
            ),
        )


def list_ratings(domain: str) -> list[RatedItem]:
    """The latest verdict for each item rated since the domain's memory was last reset."""
    with database() as db:
        return [
            RatedItem(
                provider=row["provider"],
                external_id=row["external_id"],
                verdict=row["verdict"],
                reason=row["reason"],
            )
            for row in db.execute(
                """SELECT i.provider, i.external_id, r.verdict, r.reason
                   FROM memory_ratings r
                   JOIN feed_item_versions v ON v.id = r.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE r.domain = ? AND r.event_order = (
                       SELECT r2.event_order FROM memory_ratings r2
                       JOIN feed_item_versions v2 ON v2.id = r2.version_id
                       WHERE r2.domain = r.domain AND v2.item_id = v.item_id
                       ORDER BY r2.at DESC, r2.event_order DESC LIMIT 1)""",
                (domain,),
            )
        ]

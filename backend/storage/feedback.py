import re
import sqlite3
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, PositiveInt

from ..model.content import ContentItem
from ..model.sources import Provider
from .db import database
from .run_history import store_item_version


class Feedback(BaseModel):
    id: UUID
    action: Literal["open", "save", "unsave"]
    item: ContentItem
    run_id: str | None = Field(default=None, max_length=36)
    position: PositiveInt
    surface: Literal["feed", "saved"]
    source_filter: Provider | Literal["all"] = "all"


def list_saved_items(domain: str) -> list[ContentItem]:
    with database() as db:
        return [
            ContentItem.model_validate_json(row["content"])
            for row in db.execute(
                """SELECT v.content FROM feed_saved_items s
                   JOIN feed_item_versions v ON v.id = s.version_id
                   WHERE s.domain = ? ORDER BY s.saved_at DESC, s.item_id DESC""",
                (domain,),
            )
        ]


def resolve_item(
    db: sqlite3.Connection,
    domain: str,
    item: ContentItem,
    surface: Literal["feed", "saved"],
    run_id: str | None,
) -> tuple[int, int, str, str] | None:
    """Find the stored item version an event refers to, with its run and ranker version."""
    key = (item.provider, item.external_id)
    if surface == "saved":
        row = db.execute(
            """SELECT i.id, s.version_id, s.run_id FROM feed_saved_items s
               JOIN feed_items i ON i.id = s.item_id
               WHERE s.domain = ? AND i.provider = ? AND i.external_id = ?""",
            (domain, *key),
        ).fetchone()
        return (row["id"], row["version_id"], row["run_id"], "saved-recent-v1") if row else None

    row = db.execute(
        """SELECT i.id, v.id AS version_id, r.ranker_version FROM feed_run_items ri
           JOIN feed_runs r ON r.sequence = ri.run_sequence
           JOIN feed_item_versions v ON v.id = ri.version_id
           JOIN feed_items i ON i.id = v.item_id
           WHERE r.domain = ? AND r.id = ? AND i.provider = ? AND i.external_id = ?""",
        (domain, run_id, *key),
    ).fetchone()
    if row:
        assert run_id is not None
        return row["id"], row["version_id"], run_id, row["ranker_version"]
    if run_id and re.fullmatch(r"[0-9]{13}", run_id):
        item_id, version_id = store_item_version(db, item)
        return item_id, version_id, run_id, "legacy-browser-unknown"
    return None


def record_feedback(domain: str, event: Feedback) -> ContentItem | None:
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        event_id = str(event.id)
        existing = db.execute(
            "SELECT 1 FROM feed_feedback WHERE id = ? AND domain = ?", (event_id, domain)
        ).fetchone()
        if existing is None:
            item = resolve_item(db, domain, event.item, event.surface, event.run_id)
            if item is None:
                raise LookupError("This item is no longer available in the selected run or view.")
            item_id, version_id, run_id, ranker = item
            at = datetime.now(UTC).isoformat()
            db.execute(
                """INSERT INTO feed_feedback
                   (id, domain, action, version_id, run_id, position,
                    ranker_version, surface, source_filter, at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    domain,
                    event.action,
                    version_id,
                    run_id,
                    event.position,
                    ranker,
                    event.surface,
                    event.source_filter,
                    at,
                ),
            )
            if event.action == "save":
                db.execute(
                    """INSERT INTO feed_saved_items
                       (domain, item_id, version_id, run_id, saved_at) VALUES (?, ?, ?, ?, ?)
                       ON CONFLICT (domain, item_id) DO NOTHING""",
                    (domain, item_id, version_id, run_id, at),
                )
            elif event.action == "unsave":
                db.execute(
                    "DELETE FROM feed_saved_items WHERE domain = ? AND item_id = ?",
                    (domain, item_id),
                )
        if event.action == "save":
            row = db.execute(
                """SELECT v.content FROM feed_saved_items s
                   JOIN feed_item_versions v ON v.id = s.version_id
                   JOIN feed_items i ON i.id = s.item_id
                   WHERE s.domain = ? AND i.provider = ? AND i.external_id = ?""",
                (domain, event.item.provider, event.item.external_id),
            ).fetchone()
            if row:
                return ContentItem.model_validate_json(row["content"])
    return None

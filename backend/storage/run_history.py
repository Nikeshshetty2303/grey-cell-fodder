import json
import sqlite3
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field

from ..model.content import ContentItem
from ..model.history import history_key
from ..model.judgment import RUBRIC_VERSION, Judgment
from ..model.youtube_discovery import YouTubeDiscovery, YouTubeTrace
from .db import database
from .seen import stored_history_key

RANKER_VERSION = "lanes-v5"


class RunItem(ContentItem):
    is_new: bool = Field(serialization_alias="isNew")


class SavedRun(BaseModel):
    id: str
    at: AwareDatetime
    discover: bool
    coverage: dict[str, tuple[int, int]]
    items: list[RunItem] = Field(default_factory=list)
    youtube_discovery: YouTubeDiscovery | None = None
    funnel: dict[str, Any] | None = None


def store_item_version(db: sqlite3.Connection, item: ContentItem) -> tuple[int, int]:
    key = (item.provider, item.external_id)
    db.execute(
        "INSERT INTO feed_items (provider, external_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
        key,
    )
    item_id = db.execute(
        "SELECT id FROM feed_items WHERE provider = ? AND external_id = ?", key
    ).fetchone()[0]
    # Keep archived display fields without the live counts or the per-run ranking output.
    version = (
        item_id,
        item.model_dump_json(
            exclude={"youtube_statistics", "signals", "body", "lane", "reasons", "judgment"}
        ),
    )
    db.execute(
        "INSERT INTO feed_item_versions (item_id, content) VALUES (?, ?) ON CONFLICT DO NOTHING",
        version,
    )
    version_id = db.execute(
        "SELECT id FROM feed_item_versions WHERE item_id = ? AND content = ?", version
    ).fetchone()[0]
    return item_id, version_id


def save_run(
    domain: str,
    discover: bool,
    coverage: dict[str, tuple[int, int]],
    items: list[ContentItem],
    youtube_trace: YouTubeTrace | None = None,
    funnel: dict[str, Any] | None = None,
) -> SavedRun:
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT MAX(sequence) FROM feed_runs WHERE domain = ?", (domain,)
        ).fetchone()[0]
        previous_items = {
            stored_history_key(row)
            for row in db.execute(
                """SELECT i.provider, i.external_id,
                          CASE WHEN i.provider IN ('arxiv', 'hf_papers') THEN v.content END AS paper
                   FROM feed_run_items ri
                   JOIN feed_item_versions v ON v.id = ri.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE ri.run_sequence = ?""",
                (previous,),
            )
        }
        run = SavedRun(
            id=str(uuid4()),
            at=datetime.now(UTC),
            discover=discover,
            coverage=coverage,
            youtube_discovery=YouTubeDiscovery(**youtube_trace.model_dump())
            if youtube_trace
            else None,
            funnel=funnel,
        )
        sequence = db.execute(
            """INSERT INTO feed_runs
               (id, domain, at, discover, coverage, ranker_version, youtube_discovery, funnel)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run.id,
                domain,
                run.at.isoformat(),
                discover,
                json.dumps(coverage),
                RANKER_VERSION,
                youtube_trace.model_dump_json() if youtube_trace else None,
                json.dumps(funnel) if funnel is not None else None,
            ),
        ).lastrowid
        for position, item in enumerate(items):
            key = history_key(item.provider, item.external_id, str(item.url))
            is_new = previous is not None and key not in previous_items
            _, version_id = store_item_version(db, item)
            paper_url = str(item.url) if item.provider in ("arxiv", "hf_papers") else ""
            db.execute(
                """INSERT INTO feed_exposures (domain, provider, external_id, paper_url, shown_day)
                   VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""",
                (domain, item.provider, item.external_id, paper_url, run.at.date().isoformat()),
            )
            db.execute(
                """INSERT INTO feed_run_items
                   (run_sequence, position, version_id, is_new, lane, reasons)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (sequence, position, version_id, is_new, item.lane, json.dumps(item.reasons)),
            )
            run.items.append(RunItem(**item.model_dump(), is_new=is_new))
    return run


def list_runs(domain: str) -> list[SavedRun]:
    with database() as db:
        rows = db.execute(
            """SELECT r.id, r.at, r.discover, r.coverage, r.youtube_discovery, r.funnel, v.content,
                      ri.is_new, ri.lane, ri.reasons, j.judgment
               FROM feed_runs r
               LEFT JOIN feed_run_items ri ON ri.run_sequence = r.sequence
               LEFT JOIN feed_item_versions v ON v.id = ri.version_id
               LEFT JOIN feed_items i ON i.id = v.item_id
               LEFT JOIN item_judgments j ON j.provider = i.provider
                    AND j.external_id = i.external_id AND j.rubric_version = ?
               WHERE r.domain = ?
               ORDER BY r.sequence DESC, ri.position""",
            (RUBRIC_VERSION, domain),
        )
        runs: dict[str, SavedRun] = {}
        for row in rows:
            run = runs.get(row["id"])
            if run is None:
                trace = row["youtube_discovery"]
                run = SavedRun(
                    id=row["id"],
                    at=datetime.fromisoformat(row["at"]),
                    discover=bool(row["discover"]),
                    coverage=json.loads(row["coverage"]),
                    youtube_discovery=YouTubeDiscovery.model_validate_json(trace)
                    if trace
                    else None,
                    funnel=json.loads(row["funnel"]) if row["funnel"] else None,
                )
                runs[run.id] = run
            if row["content"] is not None:
                run.items.append(
                    RunItem(
                        **json.loads(row["content"]),
                        is_new=bool(row["is_new"]),
                        lane=row["lane"],
                        reasons=json.loads(row["reasons"]) if row["reasons"] else [],
                        judgment=Judgment.model_validate_json(row["judgment"])
                        if row["judgment"]
                        else None,
                    )
                )
        return list(runs.values())


def clear_runs(domain: str) -> None:
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM feed_runs WHERE domain = ?", (domain,))
        db.execute(
            """DELETE FROM feed_item_versions AS v
               WHERE NOT EXISTS (SELECT 1 FROM feed_run_items WHERE version_id = v.id)
                 AND NOT EXISTS (SELECT 1 FROM feed_saved_items WHERE version_id = v.id)
                 AND NOT EXISTS (SELECT 1 FROM feed_feedback WHERE version_id = v.id)
                 AND NOT EXISTS (SELECT 1 FROM feed_ratings WHERE version_id = v.id)"""
        )
        db.execute(
            """DELETE FROM feed_items AS i
               WHERE NOT EXISTS (SELECT 1 FROM feed_item_versions WHERE item_id = i.id)"""
        )

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field

from ..model.content import ContentItem

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "feed.sqlite3"

SCHEMA = (
    """CREATE TABLE feed_runs (
        sequence INTEGER PRIMARY KEY,
        id TEXT NOT NULL UNIQUE,
        domain TEXT NOT NULL,
        at TEXT NOT NULL,
        discover INTEGER NOT NULL,
        coverage TEXT NOT NULL
    )""",
    "CREATE INDEX feed_runs_by_domain ON feed_runs (domain, sequence)",
    """CREATE TABLE feed_items (
        id INTEGER PRIMARY KEY,
        provider TEXT NOT NULL,
        external_id TEXT NOT NULL,
        UNIQUE (provider, external_id)
    )""",
    """CREATE TABLE feed_item_versions (
        id INTEGER PRIMARY KEY,
        item_id INTEGER NOT NULL REFERENCES feed_items(id),
        content TEXT NOT NULL,
        UNIQUE (item_id, content)
    )""",
    """CREATE TABLE feed_run_items (
        run_sequence INTEGER NOT NULL REFERENCES feed_runs(sequence) ON DELETE CASCADE,
        position INTEGER NOT NULL,
        version_id INTEGER NOT NULL REFERENCES feed_item_versions(id),
        is_new INTEGER NOT NULL,
        PRIMARY KEY (run_sequence, position)
    )""",
    "CREATE INDEX feed_run_items_by_version ON feed_run_items (version_id)",
)


class RunItem(ContentItem):
    is_new: bool = Field(serialization_alias="isNew")


class SavedRun(BaseModel):
    id: str
    at: AwareDatetime
    discover: bool
    coverage: dict[str, tuple[int, int]]
    items: list[RunItem] = Field(default_factory=list)


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    path = Path(os.environ.get("GCF_DB_PATH") or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            with db:
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version == 0:
                    for statement in SCHEMA:
                        db.execute(statement)
                    db.execute("PRAGMA user_version = 1")
                    version = 1
        if version != 1:
            raise RuntimeError(f"Unsupported feed database version: {version}")
        yield db


def save_run(
    domain: str,
    discover: bool,
    coverage: dict[str, tuple[int, int]],
    items: list[ContentItem],
) -> SavedRun:
    with _database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT MAX(sequence) FROM feed_runs WHERE domain = ?", (domain,)
        ).fetchone()[0]
        previous_items = {
            (row["provider"], row["external_id"])
            for row in db.execute(
                """SELECT i.provider, i.external_id
                   FROM feed_run_items ri
                   JOIN feed_item_versions v ON v.id = ri.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE ri.run_sequence = ?""",
                (previous,),
            )
        }
        run = SavedRun(id=str(uuid4()), at=datetime.now(UTC), discover=discover, coverage=coverage)
        sequence = db.execute(
            "INSERT INTO feed_runs (id, domain, at, discover, coverage) VALUES (?, ?, ?, ?, ?)",
            (run.id, domain, run.at.isoformat(), discover, json.dumps(coverage)),
        ).lastrowid
        for position, item in enumerate(items):
            key = (item.provider, item.external_id)
            is_new = previous is not None and key not in previous_items
            # Reuse unchanged content, while older runs keep the version they showed.
            db.execute(
                """INSERT INTO feed_items (provider, external_id) VALUES (?, ?)
                   ON CONFLICT DO NOTHING""",
                key,
            )
            item_id = db.execute(
                "SELECT id FROM feed_items WHERE provider = ? AND external_id = ?", key
            ).fetchone()[0]
            version = (item_id, item.model_dump_json())
            db.execute(
                """INSERT INTO feed_item_versions (item_id, content) VALUES (?, ?)
                   ON CONFLICT DO NOTHING""",
                version,
            )
            version_id = db.execute(
                "SELECT id FROM feed_item_versions WHERE item_id = ? AND content = ?", version
            ).fetchone()[0]
            db.execute(
                """INSERT INTO feed_run_items (run_sequence, position, version_id, is_new)
                   VALUES (?, ?, ?, ?)""",
                (sequence, position, version_id, is_new),
            )
            run.items.append(RunItem(**item.model_dump(), is_new=is_new))
    return run


def list_runs(domain: str) -> list[SavedRun]:
    with _database() as db:
        rows = db.execute(
            """SELECT r.id, r.at, r.discover, r.coverage, v.content, ri.is_new
               FROM feed_runs r
               LEFT JOIN feed_run_items ri ON ri.run_sequence = r.sequence
               LEFT JOIN feed_item_versions v ON v.id = ri.version_id
               WHERE r.domain = ?
               ORDER BY r.sequence DESC, ri.position""",
            (domain,),
        )
        runs: dict[str, SavedRun] = {}
        for row in rows:
            run = runs.get(row["id"])
            if run is None:
                run = SavedRun(
                    id=row["id"],
                    at=datetime.fromisoformat(row["at"]),
                    discover=bool(row["discover"]),
                    coverage=json.loads(row["coverage"]),
                )
                runs[run.id] = run
            if row["content"] is not None:
                run.items.append(RunItem(**json.loads(row["content"]), is_new=bool(row["is_new"])))
        return list(runs.values())


def clear_runs(domain: str) -> None:
    with _database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM feed_runs WHERE domain = ?", (domain,))
        db.execute(
            """DELETE FROM feed_item_versions AS v
               WHERE NOT EXISTS (SELECT 1 FROM feed_run_items WHERE version_id = v.id)"""
        )
        db.execute(
            """DELETE FROM feed_items AS i
               WHERE NOT EXISTS (SELECT 1 FROM feed_item_versions WHERE item_id = i.id)"""
        )

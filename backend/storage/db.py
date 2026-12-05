import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "feed.sqlite3"

RUN_HISTORY_SCHEMA = (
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

MIGRATIONS = (
    RUN_HISTORY_SCHEMA,
    (
        """CREATE TABLE source_preferences (
            domain TEXT PRIMARY KEY,
            revision INTEGER NOT NULL CHECK (revision > 0),
            settings TEXT NOT NULL
        )""",
    ),
)


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    path = Path(os.environ.get("GCF_DB_PATH") or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            db.execute("PRAGMA journal_mode = WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version < len(MIGRATIONS):
            with db:
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                for statements in MIGRATIONS[version:]:
                    for statement in statements:
                        db.execute(statement)
                    version += 1
                    db.execute(f"PRAGMA user_version = {version}")
        if version != len(MIGRATIONS):
            raise RuntimeError(f"Unsupported feed database version: {version}")
        yield db

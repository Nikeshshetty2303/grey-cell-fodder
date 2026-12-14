import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Lock

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "feed.sqlite3"
_INIT_LOCK = Lock()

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
    (
        "ALTER TABLE feed_runs ADD COLUMN ranker_version TEXT NOT NULL DEFAULT 'phase0-v1'",
        """CREATE TABLE feed_saved_items (
            domain TEXT NOT NULL,
            item_id INTEGER NOT NULL REFERENCES feed_items(id),
            version_id INTEGER NOT NULL REFERENCES feed_item_versions(id),
            run_id TEXT NOT NULL,
            saved_at TEXT NOT NULL,
            PRIMARY KEY (domain, item_id)
        )""",
        "CREATE INDEX feed_saved_items_by_version ON feed_saved_items (version_id)",
        """CREATE TABLE feed_feedback (
            id TEXT NOT NULL,
            domain TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('open', 'save', 'unsave')),
            version_id INTEGER NOT NULL REFERENCES feed_item_versions(id),
            run_id TEXT NOT NULL,
            position INTEGER NOT NULL CHECK (position > 0),
            ranker_version TEXT NOT NULL,
            surface TEXT NOT NULL,
            source_filter TEXT NOT NULL,
            at TEXT NOT NULL,
            PRIMARY KEY (domain, id)
        )""",
        "CREATE INDEX feed_feedback_by_version ON feed_feedback (version_id)",
    ),
    (
        "ALTER TABLE feed_runs ADD COLUMN youtube_discovery TEXT",
        """CREATE TABLE youtube_search_rotation (
            domain TEXT PRIMARY KEY,
            position INTEGER NOT NULL
        )""",
    ),
    (
        "ALTER TABLE feed_run_items ADD COLUMN lane TEXT",
        "ALTER TABLE feed_run_items ADD COLUMN reasons TEXT",
        """CREATE TABLE feed_ratings (
            id TEXT NOT NULL,
            domain TEXT NOT NULL,
            verdict TEXT NOT NULL CHECK (verdict IN ('up', 'down')),
            reason TEXT,
            version_id INTEGER NOT NULL REFERENCES feed_item_versions(id),
            run_id TEXT NOT NULL,
            position INTEGER NOT NULL CHECK (position > 0),
            lane TEXT,
            ranker_version TEXT NOT NULL,
            at TEXT NOT NULL,
            PRIMARY KEY (domain, id)
        )""",
        "CREATE INDEX feed_ratings_by_version ON feed_ratings (version_id)",
    ),
    (
        """CREATE TABLE item_judgments (
            provider TEXT NOT NULL,
            external_id TEXT NOT NULL,
            rubric_version TEXT NOT NULL,
            judgment TEXT NOT NULL,
            judged_at TEXT NOT NULL,
            PRIMARY KEY (provider, external_id, rubric_version)
        )""",
        """CREATE TABLE llm_calls (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            domain TEXT NOT NULL,
            model TEXT NOT NULL,
            purpose TEXT NOT NULL,
            ok INTEGER NOT NULL,
            prompt_tokens INTEGER NOT NULL,
            completion_tokens INTEGER NOT NULL,
            error TEXT
        )""",
        "CREATE INDEX llm_calls_by_at ON llm_calls (at)",
    ),
    (
        """CREATE TABLE api_usage (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            service TEXT NOT NULL,
            units INTEGER NOT NULL
        )""",
        "CREATE INDEX api_usage_by_service ON api_usage (service, at)",
    ),
    (
        """CREATE TABLE feed_exposures (
            domain TEXT NOT NULL,
            provider TEXT NOT NULL,
            external_id TEXT NOT NULL,
            paper_url TEXT NOT NULL,
            shown_day TEXT NOT NULL,
            PRIMARY KEY (domain, provider, external_id, paper_url, shown_day)
        ) WITHOUT ROWID""",
        """INSERT INTO feed_exposures
           SELECT DISTINCT r.domain, i.provider, i.external_id,
               CASE WHEN i.provider IN ('arxiv', 'hf_papers')
                    THEN json_extract(v.content, '$.url') ELSE '' END, substr(r.at, 1, 10)
           FROM feed_runs r JOIN feed_run_items ri ON r.sequence = ri.run_sequence
           JOIN feed_item_versions v ON v.id = ri.version_id
           JOIN feed_items i ON i.id = v.item_id""",
        """CREATE TABLE memory_resets (
            domain TEXT PRIMARY KEY,
            reset_at TEXT NOT NULL
        )""",
        # Keep the archive and library intact. Only recommendation readers use these views.
        """CREATE VIEW memory_feedback AS
           SELECT f.rowid AS event_order, f.* FROM feed_feedback f
           LEFT JOIN memory_resets m ON m.domain = f.domain
           WHERE m.reset_at IS NULL OR f.at > m.reset_at""",
        """CREATE VIEW memory_ratings AS
           SELECT r.rowid AS event_order, r.* FROM feed_ratings r
           LEFT JOIN memory_resets m ON m.domain = r.domain
           WHERE m.reset_at IS NULL OR r.at > m.reset_at""",
        """CREATE VIEW memory_saved_items AS
           SELECT s.* FROM feed_saved_items s
           LEFT JOIN memory_resets m ON m.domain = s.domain
           WHERE m.reset_at IS NULL OR s.saved_at > m.reset_at""",
    ),
    ("ALTER TABLE feed_runs ADD COLUMN funnel TEXT",),
)


@contextmanager
def database() -> Iterator[sqlite3.Connection]:
    path = Path(os.environ.get("GCF_DB_PATH") or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        # Concurrent first requests can race for the exclusive lock that enables WAL.
        with _INIT_LOCK:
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

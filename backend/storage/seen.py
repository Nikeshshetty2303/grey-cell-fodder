import json
import sqlite3
from collections import defaultdict
from datetime import UTC, datetime

from ..model.content import ContentItem
from ..model.history import Reaction, ReactionKind, SeenInfo, history_key
from .db import database


def stored_history_key(row: sqlite3.Row) -> tuple[str, str]:
    """Some feeds use an opaque ID, leaving the paper number only in the archived URL."""
    url = json.loads(row["paper"])["url"] if row["paper"] else ""
    return history_key(row["provider"], row["external_id"], url)


def reset_memory(domain: str) -> None:
    """Start a new recommendation history without deleting the reader's library."""
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM feed_exposures WHERE domain = ?", (domain,))
        db.execute(
            """INSERT INTO memory_resets (domain, reset_at) VALUES (?, ?)
               ON CONFLICT(domain) DO UPDATE SET reset_at = excluded.reset_at""",
            (domain, datetime.now(UTC).isoformat()),
        )


def seen_history(domain: str) -> dict[tuple[str, str], SeenInfo]:
    """On how many days each item appeared in this domain's runs, and whether it was acted on."""
    days: defaultdict[tuple[str, str], set[str]] = defaultdict(set)
    consumed: set[tuple[str, str]] = set()
    with database() as db:
        # Count dates after merging aliases. Both copies may have appeared on the same day.
        db.execute("BEGIN")
        for row in db.execute("SELECT * FROM feed_exposures WHERE domain = ?", (domain,)):
            key = history_key(row["provider"], row["external_id"], row["paper_url"])
            days[key].add(row["shown_day"])
        # Current bookmarks are library membership, independent of the preference cutoff.
        rows = db.execute(
            """WITH events(version_id) AS (
                   SELECT version_id FROM feed_saved_items WHERE domain = ?
                   UNION
                   SELECT version_id FROM memory_feedback
                   WHERE domain = ? AND action = 'open'
                   UNION
                   SELECT version_id FROM memory_ratings WHERE domain = ?
               )
               SELECT i.provider, i.external_id,
                      CASE WHEN i.provider IN ('arxiv', 'hf_papers') THEN v.content END AS paper
               FROM events e
               JOIN feed_item_versions v ON v.id = e.version_id
               JOIN feed_items i ON i.id = v.item_id""",
            (domain, domain, domain),
        )
        for row in rows:
            consumed.add(stored_history_key(row))
    return {
        key: SeenInfo(shown=len(days[key]), consumed=key in consumed)
        for key in days.keys() | consumed
    }


def reaction_history(domain: str) -> list[Reaction]:
    """One reaction per item: its latest rating, else a current save, else an open.

    Items come in the order of their deciding reaction, oldest first.
    """
    with database() as db:
        opened = db.execute(
            """SELECT v.item_id, v.content, 'open' AS kind FROM memory_feedback f
               JOIN feed_item_versions v ON v.id = f.version_id
               WHERE f.domain = ? AND f.action = 'open' ORDER BY f.at, f.event_order""",
            (domain,),
        ).fetchall()
        saved = db.execute(
            """SELECT v.item_id, v.content, 'save' AS kind FROM memory_saved_items s
               JOIN feed_item_versions v ON v.id = s.version_id
               WHERE s.domain = ? ORDER BY s.saved_at""",
            (domain,),
        ).fetchall()
        rated = db.execute(
            """SELECT v.item_id, v.content,
                      CASE WHEN r.verdict = 'up' THEN 'up'
                           ELSE COALESCE(r.reason, 'down') END AS kind
               FROM memory_ratings r
               JOIN feed_item_versions v ON v.id = r.version_id
               WHERE r.domain = ? ORDER BY r.at, r.event_order""",
            (domain,),
        ).fetchall()
    # Later rows replace earlier ones, so the order of the three lists sets the precedence.
    latest: dict[int, tuple[str, ReactionKind]] = {}
    for row in (*opened, *saved, *rated):
        latest.pop(row["item_id"], None)
        latest[row["item_id"]] = (row["content"], row["kind"])
    return [
        Reaction(ContentItem.model_validate_json(content), kind)
        for content, kind in latest.values()
    ]

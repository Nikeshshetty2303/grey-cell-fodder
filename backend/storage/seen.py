from ..model.content import ContentItem
from ..model.history import Reaction, ReactionKind, SeenInfo
from .db import database


def seen_history(domain: str) -> dict[tuple[str, str], SeenInfo]:
    """On how many days each item appeared in this domain's runs, and whether it was acted on."""
    with database() as db:
        shown = {
            (row["provider"], row["external_id"]): row["shown"]
            for row in db.execute(
                """SELECT i.provider, i.external_id,
                          COUNT(DISTINCT substr(r.at, 1, 10)) AS shown
                   FROM feed_run_items ri
                   JOIN feed_runs r ON r.sequence = ri.run_sequence
                   JOIN feed_item_versions v ON v.id = ri.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE r.domain = ?
                   GROUP BY i.id""",
                (domain,),
            )
        }
        consumed = {
            (row["provider"], row["external_id"])
            for row in db.execute(
                """SELECT i.provider, i.external_id FROM feed_feedback f
                   JOIN feed_item_versions v ON v.id = f.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE f.domain = ? AND f.action IN ('open', 'save')
                   UNION
                   SELECT i.provider, i.external_id FROM feed_ratings r
                   JOIN feed_item_versions v ON v.id = r.version_id
                   JOIN feed_items i ON i.id = v.item_id
                   WHERE r.domain = ?""",
                (domain, domain),
            )
        }
    return {
        key: SeenInfo(shown=shown.get(key, 0), consumed=key in consumed)
        for key in shown.keys() | consumed
    }


def reaction_history(domain: str) -> list[Reaction]:
    """One reaction per item: its latest rating, else a current save, else an open.

    Items come in the order of their deciding reaction, oldest first.
    """
    with database() as db:
        opened = db.execute(
            """SELECT v.item_id, v.content, 'open' AS kind FROM feed_feedback f
               JOIN feed_item_versions v ON v.id = f.version_id
               WHERE f.domain = ? AND f.action = 'open' ORDER BY f.at, f.rowid""",
            (domain,),
        ).fetchall()
        saved = db.execute(
            """SELECT v.item_id, v.content, 'save' AS kind FROM feed_saved_items s
               JOIN feed_item_versions v ON v.id = s.version_id
               WHERE s.domain = ? ORDER BY s.saved_at""",
            (domain,),
        ).fetchall()
        rated = db.execute(
            """SELECT v.item_id, v.content,
                      CASE WHEN r.verdict = 'up' THEN 'up'
                           ELSE COALESCE(r.reason, 'down') END AS kind
               FROM feed_ratings r
               JOIN feed_item_versions v ON v.id = r.version_id
               WHERE r.domain = ? ORDER BY r.at, r.rowid""",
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

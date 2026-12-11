from ..model.history import SeenInfo
from .db import database


def seen_history(domain: str) -> dict[tuple[str, str], SeenInfo]:
    """How often each item appeared in this domain's runs, and whether it was acted on."""
    with database() as db:
        shown = {
            (row["provider"], row["external_id"]): row["shown"]
            for row in db.execute(
                """SELECT i.provider, i.external_id,
                          COUNT(DISTINCT ri.run_sequence) AS shown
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

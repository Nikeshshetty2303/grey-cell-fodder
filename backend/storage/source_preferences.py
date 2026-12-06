from .db import database


def read_preferences(domain: str) -> tuple[int, str]:
    with database() as db:
        row = db.execute(
            "SELECT revision, settings FROM source_preferences WHERE domain = ?", (domain,)
        ).fetchone()
        return (row["revision"], row["settings"]) if row else (0, "{}")


def write_preferences(domain: str, settings: str, revision: int) -> int | None:
    with database() as db, db:
        if revision == 0:
            cursor = db.execute(
                """INSERT INTO source_preferences (domain, revision, settings)
                   VALUES (?, 1, ?) ON CONFLICT (domain) DO NOTHING""",
                (domain, settings),
            )
        else:
            cursor = db.execute(
                """UPDATE source_preferences SET revision = revision + 1, settings = ?
                   WHERE domain = ? AND revision = ?""",
                (settings, domain, revision),
            )
        return revision + 1 if cursor.rowcount else None


def advance_youtube_rotation(domain: str) -> int:
    with database() as db, db:
        previous = db.execute(
            """INSERT INTO youtube_search_rotation (domain, position) VALUES (?, 1)
               ON CONFLICT (domain) DO UPDATE SET position = position + 1
               RETURNING position - 1""",
            (domain,),
        ).fetchone()
        return int(previous[0])

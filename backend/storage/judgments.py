from datetime import UTC, datetime

from ..llm.gateway import LLMCall
from ..model.judgment import RUBRIC_VERSION, Judgment
from .db import database


def load_judgments() -> dict[tuple[str, str], Judgment]:
    """Every cached judgment for the current rubric. Items are judged once."""
    with database() as db:
        return {
            (row["provider"], row["external_id"]): Judgment.model_validate_json(row["judgment"])
            for row in db.execute(
                "SELECT provider, external_id, judgment FROM item_judgments"
                " WHERE rubric_version = ?",
                (RUBRIC_VERSION,),
            )
        }


def save_judgments(judgments: dict[tuple[str, str], Judgment]) -> None:
    at = datetime.now(UTC).isoformat()
    with database() as db, db:
        db.executemany(
            """INSERT INTO item_judgments
               (provider, external_id, rubric_version, judgment, judged_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (provider, external_id, rubric_version) DO UPDATE
               SET judgment = excluded.judgment, judged_at = excluded.judged_at""",
            [
                (provider, external_id, RUBRIC_VERSION, judgment.model_dump_json(), at)
                for (provider, external_id), judgment in judgments.items()
            ],
        )


def log_llm_calls(domain: str, calls: list[LLMCall]) -> None:
    with database() as db, db:
        db.executemany(
            """INSERT INTO llm_calls
               (at, domain, model, purpose, ok, prompt_tokens, completion_tokens, error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    call.at.isoformat(),
                    domain,
                    call.model,
                    call.purpose,
                    call.ok,
                    call.prompt_tokens,
                    call.completion_tokens,
                    call.error,
                )
                for call in calls
            ],
        )


def llm_failures_today() -> int:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with database() as db:
        row = db.execute("SELECT COUNT(*) FROM llm_calls WHERE at >= ? AND NOT ok", (start,))
        return int(row.fetchone()[0])


def llm_requests_today() -> int:
    """Requests made since midnight UTC, when the provider's free daily quota resets."""
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    with database() as db:
        return int(
            db.execute("SELECT COUNT(*) FROM llm_calls WHERE at >= ?", (start,)).fetchone()[0]
        )

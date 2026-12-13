import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.model.content import ContentItem
from backend.storage.db import MIGRATIONS, database
from backend.storage.run_history import save_run

SAVED = "/api/feed/saved"
FEEDBACK = "/api/feed/feedback"


def _item() -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": "arxiv",
            "external_id": "paper-1",
            "content_type": "paper",
            "title": "Original paper title",
            "url": "https://example.com/paper-1",
            "published_at": "2026-12-05T12:00:00Z",
        }
    )


class FeedbackTest(TestCase):
    def test_concurrent_first_reads_initialize_a_new_database(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            ThreadPoolExecutor(max_workers=4) as workers,
        ):
            start = Barrier(4, timeout=5)

            def read_schema_version() -> int:
                start.wait()
                with database() as db:
                    return int(db.execute("PRAGMA user_version").fetchone()[0])

            results = [workers.submit(read_schema_version) for _ in range(4)]
            self.assertEqual([result.result() for result in results], [len(MIGRATIONS)] * 4)

    def test_open_and_save_have_distinct_events_and_saved_items_survive_history_clear(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            item = _item()
            run = save_run("ai-engineering", False, {}, [item])
            # Feedback on a past run must retain the ranker that originally showed it.
            with database() as db, db:
                db.execute(
                    "UPDATE feed_runs SET ranker_version = 'lanes-v2' WHERE id = ?", (run.id,)
                )
            updated = item.model_copy(update={"title": "Revised paper title"})
            save_run("ai-engineering", True, {}, [updated])
            rendered = {
                "item": updated.model_dump(mode="json"),
                "run_id": run.id,
                "position": 3,
                "surface": "feed",
                "source_filter": "arxiv",
            }
            open_event = {**rendered, "id": str(uuid4()), "action": "open"}
            save_event = {**rendered, "id": str(uuid4()), "action": "save"}
            with TestClient(app) as client:
                self.assertEqual(client.post(FEEDBACK, json=open_event).status_code, 200)
                self.assertEqual(client.get(SAVED).json(), [])
                saved = client.post(FEEDBACK, json=save_event)
                self.assertEqual(saved.status_code, 200, saved.text)
                self.assertEqual(saved.json()["title"], item.title)
                self.assertEqual(client.post(FEEDBACK, json=save_event).json(), saved.json())
                self.assertEqual(client.delete("/api/feed/runs").status_code, 204)
                self.assertEqual(client.get("/api/feed/runs").json(), [])

            with TestClient(app) as reopened:
                self.assertEqual(reopened.get(SAVED).json(), [saved.json()])
                unsave = {
                    "id": str(uuid4()),
                    "action": "unsave",
                    "item": saved.json(),
                    "surface": "saved",
                    "position": 1,
                }
                self.assertEqual(reopened.post(FEEDBACK, json=unsave).status_code, 200)
                self.assertEqual(reopened.get(SAVED).json(), [])

            with closing(sqlite3.connect(Path(tmp) / "feed.sqlite3")) as db:
                events = db.execute(
                    """SELECT action, run_id, position, ranker_version, surface, source_filter
                       FROM feed_feedback ORDER BY at"""
                ).fetchall()
                self.assertEqual(
                    events,
                    [
                        ("open", run.id, 3, "lanes-v2", "feed", "arxiv"),
                        ("save", run.id, 3, "lanes-v2", "feed", "arxiv"),
                        ("unsave", run.id, 1, "saved-recent-v1", "saved", "all"),
                    ],
                )

    def test_browser_only_runs_can_be_saved_but_unknown_sqlite_runs_are_rejected(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            event = {
                "id": str(uuid4()),
                "action": "save",
                "item": _item().model_dump(mode="json"),
                "run_id": str(uuid4()),
                "position": 1,
                "surface": "feed",
            }
            self.assertEqual(client.post(FEEDBACK, json=event).status_code, 404)
            saved = client.post(FEEDBACK, json={**event, "run_id": "1796480000000"})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(client.get(SAVED).json(), [saved.json()])
            with closing(sqlite3.connect(Path(tmp) / "feed.sqlite3")) as db:
                self.assertEqual(
                    db.execute("SELECT ranker_version FROM feed_feedback").fetchone()[0],
                    "legacy-browser-unknown",
                )

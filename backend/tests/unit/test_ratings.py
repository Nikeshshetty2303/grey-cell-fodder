import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.model.content import ContentItem
from backend.model.history import SeenInfo
from backend.storage.run_history import list_runs, save_run
from backend.storage.seen import seen_history

RATINGS = "/api/feed/ratings"


def _item(external_id: str = "h1") -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": "hacker_news",
            "external_id": external_id,
            "content_type": "post",
            "title": "A story",
            "url": f"https://example.com/{external_id}",
            "published_at": "2026-12-05T12:00:00Z",
            "lane": "latest",
            "reasons": ["Discovery", "42 points on Hacker News"],
        }
    )


def _rating(item: ContentItem, run_id: str, verdict: str, reason: str | None) -> dict[str, object]:
    return {
        "id": str(uuid4()),
        "item": item.model_dump(mode="json"),
        "run_id": run_id,
        "position": 2,
        "verdict": verdict,
        "reason": reason,
    }


class RatingTest(TestCase):
    def test_lanes_and_reasons_are_archived_per_run_not_per_item_version(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            save_run("ai-engineering", False, {}, [_item()])
            different = _item().model_copy(update={"lane": "read", "reasons": ["Other"]})
            save_run("ai-engineering", False, {}, [different])

            latest, first = list_runs("ai-engineering")

            self.assertEqual(
                (first.items[0].lane, first.items[0].reasons[0]), ("latest", "Discovery")
            )
            self.assertEqual((latest.items[0].lane, latest.items[0].reasons), ("read", ["Other"]))
            with closing(sqlite3.connect(Path(tmp) / "feed.sqlite3")) as db:
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM feed_item_versions").fetchone()[0], 1
                )

    def test_a_rating_records_the_reason_and_the_latest_verdict_wins(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            item = _item()
            run = save_run("ai-engineering", False, {}, [item])
            down = _rating(item, run.id, "down", "clickbait")

            self.assertEqual(client.post(RATINGS, json=down).status_code, 204)
            self.assertEqual(client.post(RATINGS, json=down).status_code, 204)
            self.assertEqual(
                client.get(RATINGS).json(),
                [
                    {
                        "provider": "hacker_news",
                        "external_id": "h1",
                        "verdict": "down",
                        "reason": "clickbait",
                    }
                ],
            )
            self.assertEqual(
                client.post(RATINGS, json=_rating(item, run.id, "up", None)).status_code, 204
            )
            self.assertEqual(client.get(RATINGS).json()[0]["verdict"], "up")

            with closing(sqlite3.connect(Path(tmp) / "feed.sqlite3")) as db:
                rows = db.execute(
                    "SELECT verdict, reason, position, lane, ranker_version FROM feed_ratings"
                    " ORDER BY at"
                ).fetchall()
            self.assertEqual(
                rows,
                [
                    ("down", "clickbait", 2, "latest", "lanes-v2"),
                    ("up", None, 2, "latest", "lanes-v2"),
                ],
            )

    def test_bad_ratings_are_rejected(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            item = _item()
            run = save_run("ai-engineering", False, {}, [item])

            self.assertEqual(
                client.post(RATINGS, json=_rating(item, run.id, "up", "clickbait")).status_code, 422
            )
            self.assertEqual(
                client.post(RATINGS, json=_rating(item, run.id, "down", "boring")).status_code, 422
            )
            unknown = _rating(item, str(uuid4()), "down", None)
            self.assertEqual(client.post(RATINGS, json=unknown).status_code, 404)

    def test_seen_history_counts_days_and_marks_acted_on_items(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            rated, ignored = _item("rated"), _item("ignored")
            save_run("ai-engineering", False, {}, [rated, ignored])
            run = save_run("ai-engineering", False, {}, [rated, ignored])
            save_run("other-domain", False, {}, [ignored])
            client.post(RATINGS, json=_rating(rated, run.id, "down", "off_topic"))

            history = seen_history("ai-engineering")

            self.assertEqual(history[("hacker_news", "rated")], SeenInfo(shown=1, consumed=True))
            self.assertEqual(history[("hacker_news", "ignored")], SeenInfo(shown=1, consumed=False))
            self.assertEqual(client.delete("/api/feed/runs").status_code, 204)
            kept = seen_history("ai-engineering")
            self.assertEqual(kept, {("hacker_news", "rated"): SeenInfo(shown=0, consumed=True)})
            self.assertEqual(len(client.get(RATINGS).json()), 1)

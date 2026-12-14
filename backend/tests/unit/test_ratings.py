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
from backend.storage.db import MIGRATIONS, database
from backend.storage.run_history import clear_runs, list_runs, save_run, store_item_version
from backend.storage.seen import reaction_history, seen_history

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
            down = _rating(item, run.id, "down", "slop")

            self.assertEqual(client.post(RATINGS, json=down).status_code, 204)
            self.assertEqual(client.post(RATINGS, json=down).status_code, 204)
            self.assertEqual(
                client.get(RATINGS).json(),
                [
                    {
                        "provider": "hacker_news",
                        "external_id": "h1",
                        "verdict": "down",
                        "reason": "slop",
                    }
                ],
            )
            self.assertEqual([r.kind for r in reaction_history("ai-engineering")], ["slop"])
            self.assertIn("slop: (Hacker News) A story", client.get("/api/feed/persona").text)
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
                    ("down", "slop", 2, "latest", "lanes-v5"),
                    ("up", None, 2, "latest", "lanes-v5"),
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
            self.assertEqual(kept, history)
            self.assertEqual(len(client.get(RATINGS).json()), 1)

    def test_upgrade_preserves_distinct_exposure_days_after_clear(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            with patch("backend.storage.db.MIGRATIONS", MIGRATIONS[:7]), database() as db, db:
                _, version = store_item_version(db, _item())
                for idx, day in enumerate((10, 10, 11)):
                    seq = db.execute(
                        """INSERT INTO feed_runs (id, domain, at, discover, coverage)
                           VALUES (?, 'demo', ?, 0, '{}')""",
                        (str(idx), f"2026-12-{day}T11:20:00+00:00"),
                    ).lastrowid
                    db.execute(
                        """INSERT INTO feed_run_items (run_sequence, position, version_id, is_new)
                           VALUES (?, 0, ?, 0)""",
                        (seq, version),
                    )
            clear_runs("demo")
            self.assertEqual(seen_history("demo"), {("hacker_news", "h1"): SeenInfo(shown=2)})

    def test_reset_preserves_library_and_only_learns_from_new_activity(self) -> None:
        domain = "ai-engineering"
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            item = _item()
            run = save_run(domain, False, {}, [item])
            save_run("other", False, {}, [item])
            for action in ("open", "save"):
                event = dict(
                    id=str(uuid4()),
                    action=action,
                    surface="feed",
                    position=1,
                    run_id=run.id,
                    item=item.model_dump(mode="json"),
                )
                client.post("/api/feed/feedback", json=event).raise_for_status()
            client.post(RATINGS, json=_rating(item, run.id, "down", "off_topic")).raise_for_status()
            self.assertEqual(client.delete("/api/feed/memory?domain=invalid").status_code, 404)
            self.assertTrue(reaction_history(domain))
            self.assertEqual(client.delete("/api/feed/memory").status_code, 204)
            self.assertEqual(seen_history(domain), {("hacker_news", "h1"): SeenInfo(consumed=True)})
            self.assertEqual(reaction_history(domain), [])
            self.assertTrue(seen_history("other"))
            self.assertEqual(len(list_runs(domain)), 1)
            self.assertEqual(len(client.get("/api/feed/saved").json()), 1)
            self.assertEqual(client.get(RATINGS).json(), [])
            client.post(
                "/api/feed/feedback",
                json={
                    "id": str(uuid4()),
                    "action": "unsave",
                    "surface": "saved",
                    "position": 1,
                    "item": item.model_dump(mode="json"),
                },
            ).raise_for_status()
            self.assertEqual(seen_history(domain), {})
            fresh = save_run(domain, False, {}, [item])
            self.assertEqual(seen_history(domain)[("hacker_news", "h1")], SeenInfo(shown=1))
            client.post(RATINGS, json=_rating(item, fresh.id, "up", None)).raise_for_status()
            self.assertEqual([r["verdict"] for r in client.get(RATINGS).json()], ["up"])
            self.assertEqual([r.kind for r in reaction_history(domain)], ["up"])
            self.assertIn("0 opens, 1 ratings, and 0 saved", client.get("/api/feed/persona").text)

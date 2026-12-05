import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.model.content import ContentItem
from backend.storage.run_history import list_runs, save_run


def _item(external_id: str, title: str) -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": "arxiv",
            "external_id": external_id,
            "content_type": "paper",
            "title": title,
            "url": f"https://example.com/{external_id}",
            "published_at": "2026-12-05T12:00:00Z",
        }
    )


class RunHistoryTest(TestCase):
    def test_saved_runs_reopen_in_order_with_original_item_versions(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            original = _item("one", "Original title")
            updated = _item("one", "Revised title")
            stable = _item("two", "Stable title")
            new = _item("three", "New title")
            coverage = {"arxiv": (1, 2)}
            with (
                patch(
                    "backend.api.feed.refresh_feed",
                    side_effect=[([original, stable], coverage), ([new, stable, updated], {})],
                ),
                TestClient(app) as client,
            ):
                first = client.post("/api/feed/runs?discover=true", json={})
                second = client.post("/api/feed/runs", json={})
            self.assertEqual(first.status_code, 200, first.text)
            self.assertEqual(second.status_code, 200, second.text)

            with TestClient(app) as reopened:
                history = reopened.get("/api/feed/runs")
            self.assertEqual(history.status_code, 200, history.text)
            self.assertEqual(history.json(), [second.json(), first.json()])
            past, latest = first.json(), second.json()
            self.assertEqual(past["coverage"], {"arxiv": [1, 2]})
            self.assertTrue(past["discover"])
            self.assertEqual(
                [item["title"] for item in past["items"]], ["Original title", "Stable title"]
            )
            self.assertEqual([item["isNew"] for item in latest["items"]], [True, False, False])
            self.assertEqual(
                [item["title"] for item in latest["items"]],
                ["New title", "Stable title", "Revised title"],
            )
            with closing(sqlite3.connect(Path(tmp) / "feed.sqlite3")) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM feed_items").fetchone()[0], 3)
                self.assertEqual(
                    db.execute("SELECT COUNT(*) FROM feed_item_versions").fetchone()[0], 4
                )

    def test_clear_affects_only_the_selected_domain_and_empty_refresh_is_not_saved(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            patch("backend.api.feed.refresh_feed", return_value=([], {})),
            TestClient(app) as client,
        ):
            item = _item("one", "Shared item")
            other = save_run("other-domain", False, {}, [item])
            save_run("ai-engineering", False, {}, [item])

            self.assertIsNone(client.post("/api/feed/runs", json={}).json())
            self.assertEqual(len(client.get("/api/feed/runs").json()), 1)
            self.assertEqual(client.delete("/api/feed/runs?domain=invalid").status_code, 404)
            self.assertEqual(client.delete("/api/feed/runs").status_code, 204)
            self.assertEqual(client.get("/api/feed/runs").json(), [])
            self.assertEqual(list_runs("other-domain"), [other])

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.main import app
from backend.storage.db import RUN_HISTORY_SCHEMA
from backend.storage.source_preferences import write_preferences

PREFERENCES = "/api/feed/preferences"


class SourcePreferencesTest(TestCase):
    def test_substack_lists_merge_without_reactivating_duplicates(self) -> None:
        selected = {
            "id": "18b8ee59-8d5a-4666-929e-58d635c0dd5f",
            "name": "Selected",
            "target": "https://example.substack.com/feed",
            "enabled": False,
        }
        duplicate = {
            "id": "6d1299b3-c6a3-45d6-883f-17f52d5c8316",
            "name": "Duplicate discovery feed",
            "target": "https://example.substack.com",
        }
        old_discovery = {
            "id": "91f75f03-e9d9-4c6f-babb-3001067813c3",
            "name": "Previously selected for discovery",
            "target": "https://another.substack.com",
        }
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            old_settings = {
                "providers": {
                    "substack": {"custom": [selected], "discovery": [duplicate, old_discovery]}
                }
            }
            write_preferences("ai-engineering", json.dumps(old_settings), 0)
            setup = client.get(PREFERENCES).json()
            substack = setup["providers"]["substack"]
            self.assertEqual(setup["revision"], 1)
            self.assertEqual(substack["discovery"], [])
            self.assertEqual(
                [(item["id"], item["enabled"]) for item in substack["custom"]],
                [(selected["id"], False), (old_discovery["id"], True)],
            )

    def test_import_and_update_reopen_without_overwriting_or_losing_run_history(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "feed.sqlite3"
            with (
                closing(sqlite3.connect(path)) as db,
                db,
            ):
                for statement in RUN_HISTORY_SCHEMA:
                    db.execute(statement)
                db.execute(
                    """INSERT INTO feed_runs (id, domain, at, discover, coverage)
                       VALUES ('older-run', 'ai-engineering', '2026-12-05T12:00:00Z', 0, '{}')"""
                )
                db.execute("PRAGMA user_version = 1")

            with patch.dict("os.environ", {"GCF_DB_PATH": str(path)}):
                with TestClient(app) as client:
                    self.assertEqual(client.get(PREFERENCES).json()["revision"], 0)
                    imported = client.post(
                        f"{PREFERENCES}/import",
                        json={
                            "discover": True,
                            "providers": {
                                "youtube": {"enabled": False, "display_limit": 8},
                                "substack": {
                                    "discovery": [
                                        {
                                            "id": "18b8ee59-8d5a-4666-929e-58d635c0dd5f",
                                            "name": "Newsletter",
                                            "target": "https://example.substack.com/feed",
                                        }
                                    ]
                                },
                            },
                        },
                    )
                    self.assertEqual(imported.status_code, 200, imported.text)
                    initial = imported.json()
                    self.assertEqual(initial["revision"], 1)
                    substack = initial["providers"]["substack"]
                    self.assertEqual(substack["custom"][0]["name"], "Newsletter")
                    self.assertEqual(substack["discovery"], [])
                    self.assertEqual(client.get("/api/feed/runs").json()[0]["id"], "older-run")
                    repeated = client.post(f"{PREFERENCES}/import", json={"discover": False})
                    self.assertEqual(repeated.json(), initial)

                    updated = client.put(PREFERENCES, json={**initial, "discover": False})
                    self.assertEqual(updated.status_code, 200, updated.text)
                    self.assertEqual(updated.json()["revision"], 2)
                    self.assertEqual(client.put(PREFERENCES, json=initial).status_code, 409)
                    self.assertEqual(client.get(f"{PREFERENCES}?domain=unknown").status_code, 404)

                with TestClient(app) as reopened:
                    self.assertEqual(reopened.get(PREFERENCES).json(), updated.json())
                    self.assertEqual(
                        reopened.post(f"{PREFERENCES}/import", json=initial).json(), updated.json()
                    )

    def test_rejects_invalid_saved_targets_without_setting_a_revision(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            result = client.put(
                PREFERENCES,
                json={
                    "revision": 0,
                    "providers": {
                        "youtube": {
                            "custom": [
                                {
                                    "id": "18b8ee59-8d5a-4666-929e-58d635c0dd5f",
                                    "name": "Invalid channel",
                                    "target": "not-a-handle",
                                }
                            ]
                        }
                    },
                },
            )
            self.assertEqual(result.status_code, 422)
            self.assertEqual(client.get(PREFERENCES).json()["revision"], 0)

    def test_the_feed_size_is_kept_across_reloads(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            saved = client.get(PREFERENCES).json()
            self.assertEqual(saved["feed_size"], 40)
            update = client.put(PREFERENCES, json={**saved, "feed_size": 60})
            self.assertEqual(update.status_code, 200)
            self.assertEqual(client.get(PREFERENCES).json()["feed_size"], 60)

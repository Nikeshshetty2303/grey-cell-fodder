import asyncio
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend.llm.gateway import LLMCall
from backend.main import app
from backend.model.content import ContentItem
from backend.pipeline.judge import JudgeRun
from backend.pipeline.refresh import FETCHERS
from backend.storage.judgments import llm_requests_today
from backend.storage.run_history import list_runs, save_run

FREE_LEFT = {"free_model_daily_requests": {"used": 0, "limit": 50, "remaining": 50}}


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


class ConcurrentRunTest(IsolatedAsyncioTestCase):
    async def test_both_routes_share_the_last_slot_even_when_the_first_run_fails(self) -> None:
        started = asyncio.Event()
        finish = asyncio.Event()
        budgets: list[int] = []

        async def collect(
            *args: object, judge: JudgeRun, **kwargs: object
        ) -> tuple[list[ContentItem], dict[str, tuple[int, int]]]:
            budgets.append(judge.gateway.remaining)
            if len(budgets) == 1:
                judge.gateway.calls.append(LLMCall(datetime.now(UTC), "test:free", "judge", False))
                started.set()
                await finish.wait()
                raise httpx.ConnectError("offline")
            return [], {}

        settings = {name: {"enabled": False} for name in FETCHERS}
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ",
                {
                    "GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"),
                    "OPENROUTER_KEY": "",
                    "OPENROUTER_API_KEY": "",
                    "LLM_MODELS": "test:free",
                    "LLM_DAILY_REQUESTS": "1",
                    "LLM_RUN_REQUESTS": "1",
                },
            ),
            patch("backend.api.feed.openrouter_key", return_value="mock"),
            patch("backend.api.feed.fetch_key_status", AsyncMock(return_value=FREE_LEFT)),
            patch("backend.api.feed.refresh_feed", side_effect=collect),
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                first = asyncio.create_task(client.post("/api/feed/runs", json=settings))
                try:
                    await asyncio.wait_for(started.wait(), timeout=5)
                    overlapping = await client.post("/api/feed/refresh", json=settings)
                finally:
                    finish.set()
                    failed = await first
                self.assertEqual(overlapping.status_code, 409)
                self.assertIn("in progress", overlapping.json()["detail"])
                self.assertEqual(failed.status_code, 502)
                retry = await client.post("/api/feed/refresh", json=settings)
                self.assertEqual(retry.status_code, 200)
                self.assertEqual(budgets, [1, 0])
                self.assertEqual(llm_requests_today(), 1)

    async def test_cancelled_refresh_releases_the_run_guard(self) -> None:
        started = asyncio.Event()

        async def wait(*args: object, **kwargs: object) -> None:
            started.set()
            await asyncio.Event().wait()

        settings = {name: {"enabled": False} for name in FETCHERS}
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ",
                {
                    "GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"),
                    "OPENROUTER_KEY": "",
                    "OPENROUTER_API_KEY": "",
                },
            ),
            patch("backend.api.feed.refresh_feed", side_effect=wait) as refresh,
        ):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                first = asyncio.create_task(client.post("/api/feed/refresh", json=settings))
                await asyncio.wait_for(started.wait(), timeout=5)
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await first
                refresh.side_effect = None
                refresh.return_value = ([], {})
                retry = await client.post("/api/feed/runs", json=settings)
                self.assertEqual(retry.status_code, 200)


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

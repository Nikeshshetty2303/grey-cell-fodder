import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.main import app
from backend.model.content import ContentItem
from backend.model.sources import SourceTarget
from backend.pipeline.refresh import FETCHERS, SourceReport


def settings(*enabled: str) -> dict[str, dict[str, object]]:
    return {provider: {"enabled": provider in enabled} for provider in FETCHERS}


class PartialRunTest(TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(
            patch.dict(
                "os.environ",
                {
                    "GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"),
                    "OPENROUTER_KEY": "",
                    "OPENROUTER_API_KEY": "",
                    "YOUTUBE_API_KEY": "",
                },
            )
        )
        self.client = self.enterContext(TestClient(app))

    def test_failed_feed_keeps_healthy_sibling_and_reports_other_provider_failure(self) -> None:
        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            if target.name == "Slow":
                raise httpx.ReadTimeout("https://example.org/?key=private")
            return [
                ContentItem.model_validate(
                    {
                        "provider": "substack",
                        "external_id": "one",
                        "title": "Agent evaluation",
                        "url": "https://example.org/one",
                        "content_type": "article",
                        "published_at": datetime.now(UTC),
                    }
                )
            ]

        config = settings("substack", "hf_papers")
        config["substack"]["custom"] = [
            {"id": str(uuid4()), "name": name, "target": f"https://{name.lower()}.substack.com"}
            for name in ("Slow", "Working")
        ]
        with patch.dict(
            FETCHERS, substack=fetch, hf_papers=AsyncMock(side_effect=KeyError("private"))
        ):
            for endpoint in ("runs", "refresh"):
                response = self.client.post(f"/api/feed/{endpoint}", json=config)
                self.assertEqual(response.status_code, 200, response.text)
                body = response.json()
                items = body["items"] if endpoint == "runs" else body
                self.assertEqual([item["external_id"] for item in items], ["one"])
                header = response.headers["X-Source-Status"]
                self.assertNotIn("private", header)
                reports = json.loads(header)
                self.assertEqual(set(reports), {"substack", "hf_papers"})
                self.assertEqual(reports["hf_papers"]["status"], "failed")
                self.assertEqual(reports["hf_papers"]["error"], "invalid response")
                report = reports["substack"]
                self.assertEqual(report["status"], "partial")
                self.assertEqual(report["error"], "timeout")
                self.assertEqual(report["attempts"], 2)
                self.assertEqual(report["failed"], 1)
                self.assertEqual(report["fetched"], 1)
                self.assertEqual(report["shown"], 1)
                self.assertGreaterEqual(report["duration_ms"], 0)
        history = self.client.get("/api/feed/runs").json()
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["items"][0]["external_id"], "one")
        self.assertEqual(history[0]["coverage"], {})

    def test_successful_empty_source_is_distinct_from_total_outage(self) -> None:
        config = settings("hf_papers", "arxiv")
        with patch.dict(
            FETCHERS,
            arxiv=AsyncMock(side_effect=ValueError("bad data")),
            hf_papers=AsyncMock(return_value=[]),
        ):
            response = self.client.post("/api/feed/runs?discover=true", json=config)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())
        reports = json.loads(response.headers["X-Source-Status"])
        self.assertEqual(reports["hf_papers"]["status"], "ok")
        self.assertEqual(reports["arxiv"]["status"], "failed")
        self.assertEqual(reports["arxiv"]["attempts"], 1)
        with patch.dict(FETCHERS, hf_papers=AsyncMock(side_effect=httpx.ConnectError("private"))):
            for endpoint in ("runs", "refresh"):
                response = self.client.post(f"/api/feed/{endpoint}", json=settings("hf_papers"))
                self.assertEqual(response.status_code, 502)
                self.assertNotIn("private", response.text)
                self.assertEqual(
                    json.loads(response.headers["X-Source-Status"])["hf_papers"]["status"], "failed"
                )
        self.assertEqual(self.client.get("/api/feed/runs").json(), [])

    def test_missing_youtube_key_does_not_abort_other_fetches(self) -> None:
        config = settings("youtube", "hf_papers")
        config["youtube"]["custom"] = [{"id": str(uuid4()), "name": "Test", "target": "@test"}]
        with patch.dict(FETCHERS, hf_papers=AsyncMock(return_value=[])):
            response = self.client.post("/api/feed/refresh", json=config)
        self.assertEqual(response.json(), [])
        reports = json.loads(response.headers["X-Source-Status"])
        self.assertEqual(reports["youtube"]["status"], "failed")
        self.assertEqual(reports["hf_papers"]["status"], "ok")

    def test_videos_stay_and_the_run_warns_when_view_counts_fail(self) -> None:
        config = settings("youtube")
        config["youtube"]["custom"] = [{"id": str(uuid4()), "name": "Test", "target": "@test"}]
        video = ContentItem.model_validate(
            {
                "provider": "youtube",
                "external_id": "one",
                "content_type": "video",
                "title": "AI agent evaluation",
                "url": "https://example.org/one",
                "published_at": datetime.now(UTC),
            }
        )

        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            if target.kind == "search":
                raise httpx.ConnectError("offline")
            return [video]

        with (
            patch.dict("os.environ", YOUTUBE_API_KEY="mock"),
            patch.dict(FETCHERS, youtube=fetch),
            patch("backend.pipeline.refresh.fetch_youtube_details", side_effect=ValueError),
        ):
            response = self.client.post("/api/feed/runs?discover=true", json=config)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["external_id"] for item in response.json()["items"]], ["one"])
        report = json.loads(response.headers["X-Source-Status"])["youtube"]
        queries = response.json()["youtube_discovery"]["queries"]
        self.assertTrue(queries)
        self.assertTrue(all(q["status"] == "failed" for q in queries))
        # Every search, plus the details call that would have supplied view counts.
        self.assertEqual(report["failed"], len(queries) + 1)
        self.assertEqual(report["attempts"], len(queries) + 2)
        self.assertEqual(report["error"], "multiple errors")
        self.assertEqual(report["status"], "partial")


class SourceReportTest(IsolatedAsyncioTestCase):
    async def test_cancellation_is_not_a_source_failure(self) -> None:
        report = SourceReport()
        with self.assertRaises(asyncio.CancelledError):
            await report.fetch(AsyncMock(side_effect=asyncio.CancelledError)())
        self.assertEqual(report.failed, 0)

    async def test_adapter_bugs_are_logged_with_a_traceback(self) -> None:
        report = SourceReport()
        with self.assertLogs("backend.pipeline.refresh", "WARNING") as logs:
            self.assertIsNone(await report.fetch(AsyncMock(side_effect=KeyError("title"))()))
        self.assertIsNotNone(logs.records[0].exc_info)
        self.assertEqual((report.failed, report.error), (1, "invalid response"))

    async def test_feed_errors_are_logged_without_a_traceback(self) -> None:
        report = SourceReport()
        with self.assertNoLogs("backend.pipeline.refresh", "WARNING"):
            await report.fetch(AsyncMock(side_effect=httpx.ConnectError("offline"))())
        self.assertEqual(report.error, "unavailable")

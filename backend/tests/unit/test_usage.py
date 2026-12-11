from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend.api import usage as usage_api
from backend.llm.gateway import LLMCall
from backend.main import app
from backend.model.usage import RunUsage
from backend.pipeline.refresh import quota_counter
from backend.storage.judgments import log_llm_calls
from backend.storage.usage import log_api_usage, pacific_day, units_since

KEY_STATUS = {
    "is_free_tier": True,
    "free_model_daily_requests": {"used": 45, "limit": 50, "remaining": 5},
    "effective_budget": {"limit_usd": 50, "spend_usd": 0, "reset_interval": "weekly"},
}
TAVILY = {"account": {"current_plan": "Researcher", "plan_usage": 3, "plan_limit": 1000}}


class PacificDayTest(TestCase):
    def test_the_quota_day_follows_pacific_time_across_daylight_saving(self) -> None:
        winter = datetime(2026, 1, 15, 18, tzinfo=UTC)
        self.assertEqual(
            pacific_day(winter),
            (datetime(2026, 1, 15, 8, tzinfo=UTC), datetime(2026, 1, 16, 8, tzinfo=UTC)),
        )
        # 03:00 UTC on 1 July is still 30 June in California, under daylight time.
        summer = datetime(2026, 7, 1, 3, tzinfo=UTC)
        self.assertEqual(pacific_day(summer)[0], datetime(2026, 6, 30, 7, tzinfo=UTC))


class QuotaCounterTest(IsolatedAsyncioTestCase):
    async def test_searches_cost_100_units_and_other_youtube_calls_1(self) -> None:
        usage = RunUsage()
        count = quota_counter(usage)
        for url in [
            "https://www.googleapis.com/youtube/v3/search?q=agents",
            "https://www.googleapis.com/youtube/v3/videos?id=a",
            "https://www.googleapis.com/youtube/v3/channels?id=b",
            "https://hn.algolia.com/api/v1/search?query=x",
        ]:
            await count(httpx.Request("GET", url))
        self.assertEqual(usage.youtube_units, 102)


class UsageStorageTest(TestCase):
    def test_units_are_summed_from_a_moment(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            log_api_usage("youtube", 300)
            log_api_usage("youtube", 7)
            log_api_usage("other", 5)
            yesterday = datetime.now(UTC) - timedelta(days=1)
            self.assertEqual(units_since("youtube", yesterday), 307)
            self.assertEqual(units_since("youtube", datetime.now(UTC) + timedelta(hours=1)), 0)


class UsageEndpointTest(TestCase):
    def setUp(self) -> None:
        usage_api._cache.clear()

    def test_cards_report_live_numbers_estimates_and_warnings(self) -> None:
        env = {
            "OPENROUTER_KEY": "key",
            "TAVILY_API_KEY": "key",
            "TAVILY_SEARCH_ENABLED": "true",
            "YOUTUBE_API_KEY": "key",
            "LLM_DAILY_REQUESTS": "40",
        }
        key_status = AsyncMock(return_value=KEY_STATUS)
        tavily = AsyncMock(return_value=TAVILY)
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"), **env}),
            patch("backend.api.usage.fetch_key_status", key_status),
            patch("backend.api.usage.fetch_usage", tavily),
            TestClient(app) as client,
        ):
            now = datetime.now(UTC)
            log_llm_calls(
                "ai-engineering",
                [
                    LLMCall(at=now, model="a/b:free", purpose="judge", ok=True),
                    LLMCall(at=now, model="a/b:free", purpose="judge", ok=False, error="HTTP 429"),
                ],
            )
            log_api_usage("youtube", 310)

            cards = {card["service"]: card for card in client.get("/api/usage").json()}

            self.assertEqual((cards["openrouter"]["used"], cards["openrouter"]["limit"]), (45, 50))
            self.assertEqual(cards["openrouter"]["status"], "warn")
            self.assertIn("Free tier.", cards["openrouter"]["note"])
            self.assertEqual((cards["judge"]["used"], cards["judge"]["limit"]), (2, 40))
            self.assertIn("1 failed today", cards["judge"]["note"])
            self.assertEqual((cards["tavily"]["used"], cards["tavily"]["limit"]), (3, 1000))
            self.assertIn("Researcher plan", cards["tavily"]["note"])
            self.assertEqual(cards["youtube"]["used"], 310)
            self.assertTrue(cards["youtube"]["estimated"])
            self.assertIsNotNone(cards["youtube"]["resets_at"])
            self.assertEqual(cards["keyless"]["status"], "untracked")

            # A second look within the minute uses the cache; Refresh asks again.
            client.get("/api/usage")
            self.assertEqual(key_status.await_count, 1)
            client.get("/api/usage?refresh=true")
            self.assertEqual(key_status.await_count, 2)

    def test_missing_keys_show_as_unavailable_without_calling_anyone(self) -> None:
        key_status = AsyncMock()
        empty = {"OPENROUTER_KEY": "", "TAVILY_API_KEY": "", "YOUTUBE_API_KEY": ""}
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"), **empty}),
            patch("backend.api.usage.fetch_key_status", key_status),
            TestClient(app) as client,
        ):
            cards = {card["service"]: card for card in client.get("/api/usage").json()}

        for service in ("openrouter", "judge", "tavily", "youtube"):
            self.assertEqual(cards[service]["status"], "unavailable", service)
        key_status.assert_not_awaited()

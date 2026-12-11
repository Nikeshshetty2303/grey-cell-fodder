from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from backend.main import app
from backend.model.content import ContentItem
from backend.model.sources import SourceTarget
from backend.pipeline.refresh import FETCHERS
from backend.sources.youtube import fetch_youtube, fetch_youtube_details, parse_duration


class YouTubeDiscoveryTest(IsolatedAsyncioTestCase):
    async def test_details_batch_limit_and_failed_batch(self) -> None:
        requested: list[list[str]] = []

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.path, "/youtube/v3/videos")
            self.assertEqual(request.url.params["part"], "snippet,statistics,contentDetails")
            batch = request.url.params["id"].split(",")
            requested.append(batch)
            if len(requested) == 2:
                return httpx.Response(403, json={})
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": "0",
                            "statistics": {"viewCount": "123", "likeCount": "0"},
                            "contentDetails": {"duration": "PT1H2M3S"},
                            "snippet": {"channelId": "c1", "channelTitle": "Chan"},
                        }
                    ]
                },
            )

        ids = [str(i) for i in range(51)]
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            result = await fetch_youtube_details(ids, client, "test-key")

        self.assertEqual(requested, [ids[:50], ids[50:]])
        self.assertEqual(list(result), ["0"])
        self.assertEqual(
            result["0"].model_dump(),
            {
                "statistics": {"view_count": 123, "like_count": 0, "comment_count": None},
                "duration_seconds": 3723,
                "channel_id": "c1",
                "channel_title": "Chan",
            },
        )

    def test_durations_cover_clips_hours_and_live_streams(self) -> None:
        self.assertEqual(parse_duration("PT59S"), 59)
        self.assertEqual(parse_duration("PT12M"), 720)
        self.assertEqual(parse_duration("PT2H"), 7200)
        self.assertIsNone(parse_duration("P0D"))
        self.assertIsNone(parse_duration("PT"))
        self.assertIsNone(parse_duration(None))

    async def test_searches_once_per_phrase_with_the_requested_order(self) -> None:
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "id": {"videoId": "example"},
                            "snippet": {
                                "title": "Model evaluation &amp; agents",
                                "publishedAt": "2026-12-01T12:00:00Z",
                            },
                        }
                    ]
                },
            )

        target = SourceTarget(
            id="search", name="AI", kind="search", target="LLM agents", fetch_limit=5
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            items = await fetch_youtube(target, client, "test-key")
            self.assertEqual(len(requests), 1)
            most_viewed = target.model_copy(update={"youtube_search_order": "viewCount"})
            await fetch_youtube(most_viewed, client, "test-key")

        self.assertEqual(len(requests), 2)
        search = requests[0].url
        self.assertEqual(search.path, "/youtube/v3/search")
        self.assertEqual(search.params["type"], "video")
        self.assertEqual(search.params["q"], "LLM agents")
        self.assertEqual(search.params["order"], "relevance")
        self.assertEqual(requests[1].url.params["order"], "viewCount")
        self.assertEqual(search.params["maxResults"], "5")
        since = datetime.fromisoformat(search.params["publishedAfter"])
        self.assertAlmostEqual((datetime.now(UTC) - since) / timedelta(days=1), 30, places=3)
        self.assertEqual(items[0].title, "Model evaluation & agents")


class SubstackDiscoveryTest(TestCase):
    def test_public_search_is_opt_in_and_shares_the_provider_limit(self) -> None:
        calls: list[str] = []
        now = datetime.now(UTC)
        saved = ContentItem(
            provider="substack",
            external_id="rss-guid",
            content_type="article",
            title="Saved",
            url=HttpUrl("https://saved.substack.com/p/example?utm_source=rss"),
            published_at=now,
        )
        duplicate = saved.model_copy(
            update={
                "external_id": "tavily-url",
                "url": HttpUrl("https://saved.substack.com/p/example"),
            }
        )
        public = saved.model_copy(
            update={
                "external_id": "public",
                "title": "Model evaluation",
                "url": HttpUrl("https://discovery.substack.com/p/example"),
            }
        )
        extra = public.model_copy(
            update={"external_id": "extra", "url": HttpUrl("https://another.substack.com/p/extra")}
        )

        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            calls.append(target.target)
            return [saved]

        def publication(slug: str) -> dict[str, str]:
            return {"id": str(uuid4()), "name": slug, "target": f"https://{slug}.substack.com"}

        substack_settings = {
            "display_limit": 2,
            "custom": [publication("saved")],
        }
        settings = {
            "youtube": {"enabled": False},
            "hacker_news": {"enabled": False},
            "arxiv": {"enabled": False},
            "hf_papers": {"enabled": False},
            "blogs": {"enabled": False},
            "github": {"enabled": False},
            "substack": substack_settings,
        }
        search = AsyncMock(return_value=[duplicate, public, extra])
        env = {"TAVILY_SEARCH_ENABLED": "false", "TAVILY_API_KEY": "mock-token"}
        with (
            TemporaryDirectory() as tmp,
            # An empty key keeps the judge, and its network calls, out of this test.
            patch.dict(
                "os.environ",
                {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"), "OPENROUTER_KEY": ""},
            ),
            TestClient(app) as client,
            patch.dict(FETCHERS, {"substack": fetch}),
            patch("backend.pipeline.refresh.search_substack", search),
            patch.dict("os.environ", env),
        ):
            off = client.post("/api/feed/refresh?discover=true", json=settings)
            self.assertEqual(off.status_code, 200)
            self.assertEqual([item["title"] for item in off.json()], ["Saved"])
            self.assertEqual(calls, ["https://saved.substack.com/feed"])
            search.assert_not_awaited()
            profile = client.get("/api/feed/domains").json()["ai-engineering"]
            self.assertNotIn("substack", profile["discovery"]["queries"])
            calls.clear()

            with patch.dict("os.environ", {"TAVILY_SEARCH_ENABLED": "true"}):
                client.post("/api/feed/refresh?discover=false", json=settings)
                search.assert_not_awaited()
                calls.clear()
                on = client.post("/api/feed/refresh?discover=true", json=settings)
                self.assertEqual(on.status_code, 200)
                self.assertEqual(len(on.json()), 2)
                self.assertEqual(
                    {item["title"]: item["discovery_topic"] for item in on.json()},
                    {"Saved": None, "Model evaluation": "Model Evaluation"},
                )
                self.assertEqual(calls, ["https://saved.substack.com/feed"])
                search.assert_awaited_once()

                empty_sources = {**settings, "substack": {"display_limit": 1}}
                discovered = client.post("/api/feed/refresh?discover=true", json=empty_sources)
                self.assertEqual(len(discovered.json()), 1)
                search.side_effect = httpx.ConnectError("offline")
                fallback = client.post("/api/feed/refresh?discover=true", json=settings)
                self.assertEqual([item["title"] for item in fallback.json()], ["Saved"])

                substack_settings["enabled"] = False
                calls.clear()
                search.reset_mock()
                self.assertEqual(
                    client.post("/api/feed/refresh?discover=true", json=settings).json(), []
                )
                self.assertEqual(calls, [])
                search.assert_not_awaited()

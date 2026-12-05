from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from backend.main import app
from backend.model.content import ContentItem
from backend.model.sources import SourceTarget
from backend.pipeline.refresh import FETCHERS
from backend.sources.youtube import fetch_youtube


class YouTubeDiscoveryTest(IsolatedAsyncioTestCase):
    async def test_searches_once_for_recent_videos(self) -> None:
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
        search = requests[0].url
        self.assertEqual(search.path, "/youtube/v3/search")
        self.assertEqual(search.params["type"], "video")
        self.assertEqual(search.params["q"], "LLM agents")
        self.assertEqual(search.params["maxResults"], "5")
        since = datetime.fromisoformat(search.params["publishedAfter"])
        self.assertAlmostEqual((datetime.now(UTC) - since) / timedelta(days=1), 30, places=3)
        self.assertEqual(items[0].title, "Model evaluation & agents")


class SubstackDiscoveryTest(TestCase):
    def test_discovery_pool_is_opt_in_and_shares_the_provider_limit(self) -> None:
        calls: list[str] = []

        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            calls.append(target.target)
            titles = (
                ["Model evaluation", "Other news"] if "discovery" in target.target else ["Saved"]
            )
            return [
                ContentItem(
                    provider="substack",
                    external_id=title,
                    content_type="article",
                    title=title,
                    url=HttpUrl(f"https://example.com/{title.replace(' ', '-')}"),
                    published_at=datetime.now(UTC),
                )
                for title in titles
            ]

        def publication(slug: str) -> dict[str, str]:
            return {"id": str(uuid4()), "name": slug, "target": f"https://{slug}.substack.com"}

        substack_settings = {
            "display_limit": 2,
            "custom": [publication("saved")],
            "discovery": [publication("discovery"), publication("saved")],
        }
        settings = {
            "youtube": {"enabled": False},
            "hacker_news": {"enabled": False},
            "arxiv": {"enabled": False},
            "substack": substack_settings,
        }
        with TestClient(app) as client, patch.dict(FETCHERS, {"substack": fetch}):
            off = client.post("/api/feed/refresh", json=settings)
            self.assertEqual(off.status_code, 200)
            self.assertEqual([item["title"] for item in off.json()], ["Saved"])
            self.assertEqual(calls, ["https://saved.substack.com/feed"])
            calls.clear()

            on = client.post("/api/feed/refresh?discover=true", json=settings)
            self.assertEqual(on.status_code, 200)
            self.assertEqual(len(on.json()), 2)
            self.assertEqual(
                {item["title"]: item["discovery_topic"] for item in on.json()},
                {"Saved": None, "Model evaluation": "Model evaluation"},
            )
            self.assertCountEqual(
                calls, ["https://saved.substack.com/feed", "https://discovery.substack.com/feed"]
            )

            substack_settings["enabled"] = False
            calls.clear()
            self.assertEqual(
                client.post("/api/feed/refresh?discover=true", json=settings).json(), []
            )
            self.assertEqual(calls, [])

import json
from datetime import UTC, datetime
from unittest import IsolatedAsyncioTestCase

import httpx

from backend.sources.tavily import search_substack


class TavilySubstackTest(IsolatedAsyncioTestCase):
    async def test_search_restricts_hosts_and_uses_article_publication_date(self) -> None:
        urls: list[str] = []
        now = datetime(2026, 12, 6, tzinfo=UTC)

        def respond(request: httpx.Request) -> httpx.Response:
            urls.append(str(request.url))
            if request.method == "POST":
                self.assertEqual(request.headers["Authorization"], "Bearer test-key")
                body = json.loads(request.content)
                self.assertEqual(body["query"], "AI agents")
                self.assertEqual(body["search_depth"], "basic")
                self.assertEqual(body["include_domains"], ["substack.com"])
                self.assertFalse(body["include_answer"])
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "title": slug,
                                "url": url,
                                "published_date": date,
                            }
                            for slug, url, date in [
                                ("recent", "https://example.substack.com/p/recent?ref=1", None),
                                ("old", "https://example.substack.com/p/old", "2026-12-04"),
                                (
                                    "estimate",
                                    "https://example.substack.com/p/estimate",
                                    "2026-12-02",
                                ),
                                ("undated", "https://example.substack.com/p/undated", None),
                                (
                                    "outside",
                                    "https://substack.com.example.org/p/lookalike",
                                    "2026-12-03",
                                ),
                                ("profile", "https://example.substack.com/about", "2026-12-03"),
                            ]
                        ]
                    },
                )
            self.assertNotIn("Authorization", request.headers)
            if request.url.path.endswith("/recent"):
                date = "2026-12-01T12:00:00Z"
            elif request.url.path.endswith("/old"):
                date = "2025-12-01T12:00:00Z"
            else:
                return httpx.Response(404)
            return httpx.Response(
                200,
                text=(
                    '<meta property="og:image" content="https://cdn.example.com/post.png">'
                    f'<meta property="article:published_time" content="{date}">'
                ),
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            items = await search_substack("AI agents", client, "test-key", now)
        self.assertEqual([item.title for item in items], ["recent", "estimate"])
        self.assertEqual(items[0].published_at, datetime(2026, 12, 1, 12, tzinfo=UTC))
        self.assertEqual(str(items[0].url), "https://example.substack.com/p/recent")
        self.assertEqual(str(items[0].cover_url), "https://cdn.example.com/post.png")
        self.assertIsNone(items[1].cover_url)
        self.assertEqual(len(urls), 5)

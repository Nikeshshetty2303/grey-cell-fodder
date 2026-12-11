from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase

import httpx

from backend.model.sources import SourceTarget
from backend.sources.hacker_news import WINDOW_DAYS, fetch_hacker_news


class HackerNewsTest(IsolatedAsyncioTestCase):
    async def test_asks_for_recent_stories_above_the_points_floor_and_keeps_the_signals(
        self,
    ) -> None:
        requests: list[httpx.Request] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "1",
                            "title": "Evaluating agents",
                            "created_at": "2026-12-10T12:00:00Z",
                            "points": 412,
                            "num_comments": 88,
                        },
                        {"objectID": "2", "created_at": "2026-12-10T12:00:00Z", "points": 90},
                    ]
                },
            )

        target = SourceTarget(
            id="discovery", name="Agents", kind="search", target="AI agents", min_points=20
        )
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            items = await fetch_hacker_news(target, client)
            await fetch_hacker_news(target.model_copy(update={"min_points": 0}), client)

        params = requests[0].url.params
        self.assertEqual(requests[0].url.path, "/api/v1/search_by_date")
        self.assertEqual(params["query"], "AI agents")
        self.assertEqual(params["tags"], "story")
        filters = params["numericFilters"].split(",")
        self.assertIn("points>=20", filters)
        since = int(next(f for f in filters if f.startswith("created_at_i>")).split(">")[1])
        age = datetime.now(UTC) - datetime.fromtimestamp(since, UTC)
        self.assertAlmostEqual(age / timedelta(days=1), WINDOW_DAYS, places=2)
        self.assertNotIn("points", requests[1].url.params["numericFilters"])

        self.assertEqual([item.title for item in items], ["Evaluating agents"])
        self.assertEqual(
            items[0].signals.model_dump() if items[0].signals else None,
            {
                "points": 412,
                "comments": 88,
                "duration_seconds": None,
            },
        )

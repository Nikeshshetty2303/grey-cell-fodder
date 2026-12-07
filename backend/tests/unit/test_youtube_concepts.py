from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from pydantic import HttpUrl

from backend.config.domains import YouTubeConcept
from backend.main import app
from backend.model.content import ContentItem, YouTubeStatistics
from backend.model.sources import SourceTarget
from backend.model.youtube_discovery import YouTubeTrace
from backend.pipeline.ranking import select_provider_items
from backend.pipeline.refresh import FETCHERS
from backend.pipeline.youtube_discovery import plan_queries


class YouTubeConceptTest(TestCase):
    def test_allocation_reserves_slots_after_deduplication_and_backfills(self) -> None:
        now = datetime.now(UTC)

        def make(key: str) -> ContentItem:
            return ContentItem(
                provider="youtube",
                external_id=key,
                title=key,
                url=HttpUrl(f"https://www.youtube.com/watch?v={key}"),
                published_at=now,
                content_type="video",
            )

        selected = [(f"channel-{i}", [make(f"s{i}")]) for i in range(6)]
        discovered = [(make("s0"), "Topic"), *[(make(f"d{i}"), "Topic") for i in range(10)]]
        for saved, found, limit, expected in [
            (selected, discovered, 10, (3, 7)),
            (selected[:1], discovered, 10, (1, 9)),
            (selected, discovered[:2], 6, (5, 1)),
            ([], discovered, 10, (0, 10)),
            (selected, discovered, 2, (1, 1)),
            (selected, discovered, 1, (1, 0)),
        ]:
            with self.subTest(limit=limit, expected=expected):
                results, coverage = select_provider_items(
                    saved, found, {}, now, limit, selected_share=30
                )
                saved_count = sum(bool(candidate.targets) for candidate in results)
                self.assertEqual((saved_count, len(results) - saved_count), expected)
                self.assertEqual(coverage, (saved_count, len(saved)))
                self.assertEqual(len({c.item.external_id for c in results}), len(results))

    def test_queries_rotate_and_identical_phrases_keep_both_concepts(self) -> None:
        concepts = [
            YouTubeConcept(name="Evaluation", phrases=["eval walkthrough", "LLM testing"]),
            YouTubeConcept(name="Agents", phrases=["agent tools", " Eval   Walkthrough "]),
            YouTubeConcept(name="Inference", phrases=["vLLM profiling"]),
            YouTubeConcept(name="Disabled", phrases=["ignore this"], enabled=False),
        ]
        first = plan_queries(concepts, 0)
        self.assertEqual(
            [query.phrase for query in first], ["eval walkthrough", "agent tools", "vLLM profiling"]
        )
        self.assertEqual(first[0].concepts, ["Evaluation", "Agents"])
        self.assertIn("LLM testing", [query.phrase for query in plan_queries(concepts, 1)])

    def test_same_phrase_can_use_both_orders_and_legacy_queries_keep_their_order(self) -> None:
        concepts = [
            YouTubeConcept(name="A", phrases=["model release"]),
            YouTubeConcept(name="B", phrases=["Model Release"], search_order="viewCount"),
        ]
        queries = plan_queries(concepts, 0)
        self.assertEqual(
            [(query.concepts, query.search_order) for query in queries],
            [(["A"], "relevance"), (["B"], "viewCount")],
        )
        legacy = YouTubeTrace.model_validate({"queries": [{"phrase": "old", "concepts": ["A"]}]})
        self.assertEqual(legacy.queries[0].search_order, "viewCount")

    def test_run_uses_saved_concepts_and_preserves_candidate_evidence(self) -> None:
        searches: list[str] = []
        search_orders: dict[str, str] = {}
        now = datetime.now(UTC)

        def item(video_id: str) -> ContentItem:
            age = {"agents": 10, "inference": 5, "picked": 2}.get(video_id, 0)
            return ContentItem(
                provider="youtube",
                external_id=video_id,
                title=f"Video {video_id}",
                url=HttpUrl(f"https://www.youtube.com/watch?v={video_id}"),
                published_at=now - timedelta(days=age),
                content_type="video",
            )

        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            if target.kind != "search":
                return [item("picked")]
            self.assertEqual(target.fetch_limit, 15)
            searches.append(target.target)
            search_orders[target.target] = target.youtube_search_order
            if target.target == "offline":
                raise httpx.ConnectError("mock search failure")
            return [item("picked"), item(target.target), item("shared")]

        concepts = [
            {"name": "A", "phrases": ["agents", "implementation"], "terms": ["tool calling"]},
            {"name": "B", "phrases": ["inference"], "search_order": "viewCount"},
            {"name": "C", "phrases": ["offline"]},
            {"name": "Hidden", "phrases": ["never"], "enabled": False},
        ]
        settings = {
            "arxiv": {"enabled": False},
            "hacker_news": {"enabled": False},
            "substack": {"enabled": False},
            "youtube": {
                "display_limit": 3,
                "custom": [{"id": str(uuid4()), "name": "Picked channel", "target": "@picked"}],
            },
        }
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.db"), "YOUTUBE_API_KEY": "test"}
            ),
            patch.dict(FETCHERS, {"youtube": fetch}),
            patch(
                "backend.pipeline.refresh.fetch_youtube_statistics",
                return_value={"agents": YouTubeStatistics(view_count=150, like_count=0)},
            ) as fetch_statistics,
            TestClient(app) as client,
        ):
            saved = client.put("/api/feed/preferences", json={"revision": 0, "concepts": concepts})
            self.assertEqual(saved.status_code, 200, saved.text)
            updated = client.put("/api/feed/preferences", json={"revision": 1, "discover": True})
            self.assertEqual(updated.json()["concepts"], saved.json()["concepts"])
            response = client.post("/api/feed/runs?discover=true", json=settings)
            self.assertEqual(response.status_code, 200, response.text)
            run = response.json()
            trace = run["youtube_discovery"]
            self.assertEqual(searches, ["agents", "inference", "offline"])
            self.assertEqual(
                search_orders,
                {"agents": "relevance", "inference": "viewCount", "offline": "relevance"},
            )
            self.assertEqual(
                [(q["status"], q["result_count"]) for q in trace["queries"]],
                [("ok", 3), ("ok", 3), ("failed", 0)],
            )
            self.assertEqual(trace["unique_candidates"], 4)
            self.assertEqual(trace["selected_overlap"], 1)
            overlap = next(
                candidate for candidate in trace["candidates"] if candidate["from_selected_channel"]
            )
            self.assertEqual(overlap["concepts"], ["A", "B"])
            self.assertEqual(overlap["queries"], ["agents", "inference"])
            self.assertTrue(overlap["shown"])
            self.assertEqual(len(run["items"]), 3)
            self.assertEqual(
                [entry["external_id"] for entry in run["items"] if entry["discovery_topic"]],
                ["agents", "inference"],
            )
            fetch_statistics.assert_awaited_once()
            self.assertCountEqual(
                fetch_statistics.call_args.args[0], ["picked", "agents", "inference"]
            )
            agents = next(entry for entry in run["items"] if entry["external_id"] == "agents")
            self.assertEqual(
                agents["youtube_statistics"],
                {"view_count": 150, "like_count": 0, "comment_count": None},
            )
            selected = next(entry for entry in run["items"] if entry["external_id"] == "picked")
            self.assertIsNone(selected["discovery_topic"])
            archive = client.get("/api/feed/runs").json()[0]
            self.assertEqual(
                [entry["external_id"] for entry in archive["items"]],
                [entry["external_id"] for entry in run["items"]],
            )
            self.assertTrue(all(entry["youtube_statistics"] is None for entry in archive["items"]))
            archived = archive["youtube_discovery"]
            self.assertEqual(archived["queries"], trace["queries"])
            self.assertEqual(archived["candidates"], [])

            searches.clear()
            client.post("/api/feed/runs?discover=false", json=settings)
            self.assertEqual(searches, [])
            client.post("/api/feed/runs?discover=true", json=settings)
            self.assertEqual(searches, ["inference", "offline", "implementation"])

            client.put("/api/feed/preferences", json={"revision": 2, "concepts": []})
            searches.clear()
            off = client.post("/api/feed/runs?discover=true", json=settings)
            self.assertIsNone(off.json()["youtube_discovery"])
            self.assertEqual(searches, [])

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import HttpUrl

from backend.config.domains import load_domains
from backend.main import app
from backend.model.content import ContentItem
from backend.model.history import Reaction, ReactionKind
from backend.pipeline.affinity import (
    Preferences,
    describe_preferences,
    learn_preferences,
    source_key,
)
from backend.pipeline.lanes import RankingContext, allocate
from backend.pipeline.ranking import Candidate
from backend.storage.db import database
from backend.storage.run_history import save_run
from backend.storage.seen import reaction_history, seen_history

NOW = datetime(2026, 12, 11, tzinfo=UTC)
TOPICS = {"Agents": ["agents"]}


def item(external_id: str, url: str | None = None, **kwargs: object) -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": "blogs",
            "external_id": external_id,
            "content_type": "article",
            "title": f"Agents {external_id}",
            "url": HttpUrl(url or f"https://{external_id}.example.com/post"),
            "published_at": NOW,
            **kwargs,
        }
    )


class SourceKeyTest(TestCase):
    def test_the_key_names_the_publisher(self) -> None:
        video = item("v", provider="youtube", content_type="video", channel="Some Channel")
        release = item("r", "https://github.com/Org/Repo/releases/tag/v1")
        paper = item("p", provider="arxiv", content_type="paper")
        thread = item("t", "https://news.ycombinator.com/item?id=1")

        self.assertEqual(source_key(item("a", "https://www.blog.dev/x")), "blog.dev")
        self.assertEqual(source_key(video), "youtube:some channel")
        self.assertEqual(source_key(release), "github.com/org/repo")
        self.assertIsNone(source_key(paper))
        self.assertIsNone(source_key(thread))
        self.assertIsNone(source_key(item("u", provider="youtube", content_type="video")))


class LearnTest(TestCase):
    def learn(self, *kinds: ReactionKind) -> Preferences:
        reactions = [
            Reaction(item(f"i{i}", f"https://blog.dev/{i}"), kind) for i, kind in enumerate(kinds)
        ]
        return learn_preferences(reactions, TOPICS)

    def test_one_skip_moves_a_source_only_a_little(self) -> None:
        self.assertAlmostEqual(self.learn("clickbait").sources["blog.dev"], -0.25)
        self.assertAlmostEqual(self.learn("up", "up", "up").sources["blog.dev"], 0.5)

    def test_each_reason_touches_only_what_it_is_about(self) -> None:
        clickbait = self.learn("clickbait")
        off_topic = self.learn("off_topic")
        seen = self.learn("seen_it")

        self.assertEqual(clickbait.topics, {})
        self.assertAlmostEqual(off_topic.topics["Agents"], -0.25)
        self.assertEqual((seen.sources, seen.topics, seen.depth_lean), ({}, {}, 0.0))
        self.assertGreater(self.learn("too_basic").depth_lean, 0)
        self.assertLess(self.learn("too_advanced").depth_lean, 0)

    def test_a_liked_source_outranks_a_rejected_one(self) -> None:
        preferences = learn_preferences(
            [
                Reaction(item("old-good", "https://good.dev/a"), "up"),
                Reaction(item("old-bad", "https://bad.dev/a"), "clickbait"),
            ],
            TOPICS,
        )
        candidates = [
            Candidate(item(name, f"https://{name}.dev/b"), {("id", name)})
            for name in ("bad", "new", "good")
        ]
        ctx = RankingContext.build(
            [],
            load_domains()["ai-engineering"].quality,
            TOPICS,
            {},
            {},
            10,
            preferences=preferences,
        )

        selected = allocate(candidates, ctx, NOW, {})

        self.assertEqual([c.item.external_id for c in selected], ["good", "new", "bad"])


class DescribeTest(TestCase):
    def test_only_clear_signals_are_named(self) -> None:
        preferences = Preferences(
            sources={"good.dev": 0.5, "meh.dev": 0.1, "youtube:hype tv": -0.4},
            topics={"Agents": 0.3, "Crypto": -0.25},
            depth_lean=0.3,
        )

        self.assertEqual(
            describe_preferences(preferences),
            "- Sources you favour: good.dev\n"
            "- Sources you skip: hype tv (YouTube)\n"
            "- Topics you engage with: Agents\n"
            "- Topics you mark off-topic: Crypto\n"
            "- You find intro material too basic.",
        )
        self.assertEqual(describe_preferences(Preferences()), "")


class LaneConfigTest(TestCase):
    def test_lanes_are_defined_by_format_so_any_provider_can_qualify(self) -> None:
        lanes = load_domains()["ai-engineering"].lanes

        self.assertTrue(all(not lane.providers and lane.content_types for lane in lanes))
        learn = next(lane for lane in lanes if lane.id == "learn")
        self.assertIn("post", learn.content_types)


class HistoryTest(TestCase):
    def test_reruns_on_one_day_count_once_and_the_latest_rating_wins(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            shown = item("a")
            runs = [save_run("ai-engineering", False, {}, [shown]) for _ in range(3)]
            self.assertEqual(seen_history("ai-engineering")[("blogs", "a")].shown, 1)
            with database() as db, db:
                db.execute(
                    "UPDATE feed_runs SET at = '2026-01-01T10:00:00+00:00' WHERE id = ?",
                    (runs[0].id,),
                )
            self.assertEqual(seen_history("ai-engineering")[("blogs", "a")].shown, 2)

            event = {
                "item": json.loads(shown.model_dump_json()),
                "run_id": runs[-1].id,
                "position": 1,
            }
            client.post(
                "/api/feed/feedback",
                json={**event, "id": str(uuid4()), "action": "open", "surface": "feed"},
            ).raise_for_status()
            self.assertEqual([r.kind for r in reaction_history("ai-engineering")], ["open"])
            for verdict, reason in (("up", None), ("down", "off_topic")):
                client.post(
                    "/api/feed/ratings",
                    json={**event, "id": str(uuid4()), "verdict": verdict, "reason": reason},
                ).raise_for_status()

            self.assertEqual([r.kind for r in reaction_history("ai-engineering")], ["off_topic"])

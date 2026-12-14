import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.config.domains import Lane, LaneWeights, QualityConfig
from backend.llm.gateway import Gateway, configured_models, is_free, parse_json_object
from backend.main import app
from backend.model.content import ContentItem
from backend.model.judgment import Judgment
from backend.model.sources import SourceTarget
from backend.pipeline import refresh
from backend.pipeline.judge import (
    BATCH_SIZE,
    MIN_REPLY_TOKENS,
    JudgeRun,
    _judge_batch,
    evidence,
    judge_items,
)
from backend.pipeline.lanes import RankingContext, allocate, shortlist
from backend.pipeline.ranking import Candidate
from backend.sources.hacker_news import find_discussion
from backend.sources.youtube import fetch_channel_subscribers, fetch_transcript
from backend.storage.judgments import (
    llm_requests_today,
    load_judgments,
    log_llm_calls,
    save_judgments,
)

NOW = datetime(2026, 12, 11, tzinfo=UTC)


def item(key: str, title: str = "", provider: str = "blogs", **kwargs: object) -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": provider,
            "external_id": key,
            "content_type": "video" if provider == "youtube" else "article",
            "title": title or key,
            "url": f"https://example.com/{key}",
            "published_at": NOW - timedelta(hours=6),
            **kwargs,
        }
    )


def judgment(fit: int = 4, **kwargs: object) -> Judgment:
    fields = {
        "fit": fit,
        "depth": "practitioner",
        "substance": 4,
        "hype": 1,
        "vendor_pitch": False,
        "format": "talk",
        "why": "Worth it.",
    }
    return Judgment.model_validate({**fields, **kwargs})


def reply(content: str, model: str = "x/model:free") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": model,
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50},
        },
    )


class GatewayTest(IsolatedAsyncioTestCase):
    def test_only_free_models_are_ever_configured(self) -> None:
        self.assertTrue(is_free("vendor/model:free"))
        self.assertTrue(is_free("openrouter/free"))
        self.assertFalse(is_free("openai/gpt-5"))
        with patch.dict("os.environ", {"LLM_MODELS": "openai/gpt-5, a/b:free ,openrouter/free"}):
            self.assertEqual(configured_models(), ["a/b:free", "openrouter/free"])

    def test_replies_are_read_even_inside_code_fences(self) -> None:
        self.assertEqual(parse_json_object('```json\n{"items": []}\n```'), {"items": []})
        self.assertIsNone(parse_json_object("no json here"))

    async def test_falls_back_to_the_next_free_model_and_counts_every_attempt(self) -> None:
        seen: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            model = json.loads(request.content)["model"]
            seen.append(model)
            if model == "busy/model:free":
                return httpx.Response(429, json={"error": "rate limited"})
            return reply('Here you go: {"items": [1]}', model=model)

        gateway = Gateway("key", ["busy/model:free", "paid/model", "ok/model:free"], budget=5)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            result = await gateway.complete_json(client, "s", "u", purpose="judge", max_tokens=100)

        self.assertEqual(result, ({"items": [1]}, "ok/model:free"))
        self.assertEqual(seen, ["busy/model:free", "ok/model:free"])
        self.assertEqual([call.ok for call in gateway.calls], [False, True])
        self.assertEqual(gateway.calls[0].error, "HTTP 429")
        self.assertEqual(gateway.remaining, 3)

    async def test_stops_when_the_budget_is_spent(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        gateway = Gateway("key", ["a/b:free", "c/d:free"], budget=1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            self.assertIsNone(
                await gateway.complete_json(client, "s", "u", purpose="judge", max_tokens=100)
            )
        self.assertEqual(len(gateway.calls), 1)


class JudgeTest(IsolatedAsyncioTestCase):
    async def test_cancelled_judging_drains_the_in_flight_request(self) -> None:
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def respond(request: httpx.Request) -> httpx.Response:
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()
            raise AssertionError("Request should have been cancelled")

        gateway = Gateway("key", ["a/b:free"], budget=1)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            task = asyncio.create_task(judge_items([item("one")], "Persona.", gateway, client, {}))
            await asyncio.wait_for(started.wait(), timeout=5)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(stopped.is_set())
            self.assertEqual(gateway.remaining, 0)

    async def test_only_unambiguous_batch_ids_reach_the_cache(self) -> None:
        batch = [item(key) for key in ("first", "second", "third", "fourth", "last")]
        fields = judgment().model_dump()
        entries = [
            {**fields, "id": "item 2", "fit": 5},
            {**fields, "id": 1},
            {**fields, "id": "item 1", "fit": 1},
            {**fields, "id": "1"},
            {**fields, "id": 0},
            {**fields, "id": "item -1"},
            {**fields, "id": len(batch) + 1},
            {**fields, "id": "+3"},
            {**fields, "id": 3.0},
            fields,
            None,
        ]
        transport = httpx.MockTransport(lambda _: reply(json.dumps({"items": entries})))
        gateway = Gateway("key", ["a/b:free"], budget=1)
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            async with httpx.AsyncClient(transport=transport) as client:
                found = await judge_items(batch, "Persona.", gateway, client, {})
            expected = {("blogs", "second"): judgment(fit=5, model="x/model:free")}
            self.assertEqual(found, expected)
            save_judgments(found)
            self.assertEqual(load_judgments(), expected)

    async def test_malformed_items_leave_the_batch_unjudged(self) -> None:
        for value in (None, 42, "item 1", {"id": 1}):
            with self.subTest(items=value):
                body = json.dumps({"items": value})
                transport = httpx.MockTransport(lambda _, body=body: reply(body))
                gateway = Gateway("key", ["a/b:free"], budget=1)
                async with httpx.AsyncClient(transport=transport) as client:
                    found = await _judge_batch([item("one")], "Persona.", gateway, client, {})
                self.assertEqual(found, {})
                self.assertEqual(gateway.remaining, 0)

    async def test_items_are_judged_in_batches_and_bad_entries_are_skipped(self) -> None:
        prompts: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            prompt = json.loads(request.content)["messages"][1]["content"]
            prompts.append(prompt)
            count = prompt.count("[item ")
            entries = [
                {
                    "id": f"item {n}" if n % 2 else str(n),
                    "fit": 9 if n == 2 else 4,
                    "depth": "practitioner",
                    "substance": 3,
                    "hype": 1,
                    "vendor_pitch": False,
                    "format": "tutorial",
                    "why": "Concrete and current.",
                }
                for n in range(1, count + 1)
            ]
            return reply(json.dumps({"items": entries}))

        items = [item(f"i{n}") for n in range(BATCH_SIZE + 3)]
        gateway = Gateway("key", ["a/b:free"], budget=5)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            found = await judge_items(items, "Wants practitioner content.", gateway, client, {})

        self.assertEqual(len(prompts), 2)
        self.assertIn("Wants practitioner content.", prompts[0])
        # The second item of each batch had an out-of-range score and was dropped.
        self.assertNotIn(("blogs", "i1"), found)
        self.assertEqual(len(found), BATCH_SIZE + 3 - 2)
        self.assertEqual(found[("blogs", "i0")].model, "x/model:free")

    async def test_even_one_item_gets_enough_room_to_finish_its_reply(self) -> None:
        limits: list[int] = []

        def respond(request: httpx.Request) -> httpx.Response:
            limits.append(json.loads(request.content)["max_tokens"])
            return reply('{"items": []}')

        gateway = Gateway("key", ["a/b:free"], budget=5)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await judge_items([item("one")], "Persona.", gateway, client, {})
            await judge_items([item(f"i{n}") for n in range(BATCH_SIZE)], "P.", gateway, client, {})

        self.assertEqual(limits[0], MIN_REPLY_TOKENS)
        self.assertGreater(limits[1], MIN_REPLY_TOKENS)

    def test_evidence_prefers_a_transcript_and_reports_the_channel(self) -> None:
        video = item(
            "v",
            "A talk",
            provider="youtube",
            snippet="Short description.",
            signals={"author": "AI Engineer", "subscribers": 250_000, "duration_seconds": 1500},
        )
        text = evidence(video, "So today we build a harness from scratch")
        self.assertIn("channel: AI Engineer, 250,000 subscribers", text)
        self.assertIn("length: 25 min", text)
        self.assertIn("transcript start: So today we build", text)
        self.assertNotIn("Short description.", text)

        post = item("p", body="<p>Words here</p><pre>code</pre> https://arxiv.org/abs/2612.00001")
        self.assertIn("1 code blocks, 1 paper links", evidence(post, None))


class JudgedRankingTest(TestCase):
    lane = Lane(
        id="all",
        name="All",
        slots=10,
        min_relevance=0.5,
        weights=LaneWeights(relevance=0.5, quality=1.5, trust=0.3),
    )

    def context(self, judgments: dict[tuple[str, str], Judgment]) -> RankingContext:
        quality = QualityConfig(depth_penalty={"intro": 0.4})
        return RankingContext.build(
            [self.lane], quality, {"Agents": ["agents"]}, {}, {}, 10, judgments=judgments
        )

    def test_the_judge_overrules_keywords_both_ways(self) -> None:
        pitch = Candidate(item("pitch", "Agents for the enterprise"), {("id", "pitch")})
        gem = Candidate(item("gem", "Notes from building a harness"), {("id", "gem")})
        judgments = {
            ("blogs", "pitch"): judgment(fit=4, vendor_pitch=True, substance=1, format="promo"),
            ("blogs", "gem"): judgment(fit=5, substance=5),
        }

        selected = allocate([pitch, gem], self.context(judgments), NOW)

        # The pitch matched a topic word but sells something. The gem matched none.
        self.assertEqual([c.item.external_id for c in selected], ["gem"])
        self.assertEqual(selected[0].item.judgment, judgments[("blogs", "gem")])

    def test_a_pitch_with_substance_or_release_news_is_kept(self) -> None:
        talk = Candidate(item("talk", "Agents at scale"), {("id", "talk")})
        launch = Candidate(item("launch", "Agents model launch"), {("id", "launch")})
        judgments = {
            ("blogs", "talk"): judgment(vendor_pitch=True, substance=4, format="talk"),
            ("blogs", "launch"): judgment(vendor_pitch=True, substance=1, format="release"),
        }

        selected = allocate([talk, launch], self.context(judgments), NOW)

        self.assertCountEqual([c.item.external_id for c in selected], ["talk", "launch"])

    def test_a_launch_post_is_not_dropped_or_marked_down_for_being_introductory(self) -> None:
        launch = Candidate(item("launch", "Introducing a new agents model"), {("id", "launch")})
        essay = Candidate(item("essay", "Agents explained"), {("id", "essay")})
        judgments = {
            ("blogs", "launch"): judgment(fit=3, depth="intro", substance=1, format="release"),
            ("blogs", "essay"): judgment(fit=3, depth="intro", substance=1, format="opinion"),
        }
        quality = QualityConfig(depth_penalty={"intro": 0.4}, drop_thin_intro=True)
        ctx = RankingContext.build(
            [self.lane], quality, {"Agents": ["agents"]}, {}, {}, 10, judgments=judgments
        )

        self.assertEqual(
            [c.item.external_id for c in allocate([launch, essay], ctx, NOW)], ["launch"]
        )

    def test_weak_and_thin_intro_discoveries_are_dropped_when_configured(self) -> None:
        names = ["weak", "thin", "solid-intro", "good"]
        candidates = [Candidate(item(name, "Agents"), {("id", name)}) for name in names]
        judgments = {
            ("blogs", "weak"): judgment(fit=2),
            ("blogs", "thin"): judgment(fit=4, depth="intro", substance=2),
            ("blogs", "solid-intro"): judgment(fit=4, depth="intro", substance=4),
            ("blogs", "good"): judgment(fit=3),
        }
        quality = QualityConfig(min_discovery_fit=3, drop_thin_intro=True)
        ctx = RankingContext.build(
            [self.lane], quality, {"Agents": ["agents"]}, {}, {}, 10, judgments=judgments
        )

        selected = allocate(candidates, ctx, NOW)

        self.assertCountEqual([c.item.external_id for c in selected], ["solid-intro", "good"])

    def test_followed_items_the_judge_dislikes_stay_but_rank_lower(self) -> None:
        mine = Candidate(item("mine", "Agents weekly"), {("id", "mine")}, targets={"me"})
        good = Candidate(item("good", "Agents in practice"), {("id", "good")})
        judgments = {
            ("blogs", "mine"): judgment(fit=1, depth="intro"),
            ("blogs", "good"): judgment(fit=5),
        }

        selected = allocate([mine, good], self.context(judgments), NOW)

        self.assertEqual([c.item.external_id for c in selected], ["good", "mine"])

    def test_judged_releases_go_to_the_news_lane_even_when_another_fills_first(self) -> None:
        # Articles has fewer candidates than What's new, so it fills first.
        news = Lane(id="news", name="News", slots=2, content_types=["article", "video"])
        reads = Lane(
            id="reads",
            name="Reads",
            slots=2,
            content_types=["article"],
            exclude_formats=["release", "news"],
        )
        launch = Candidate(item("launch", "Introducing a model"), {("id", "launch")})
        essay = Candidate(item("essay", "Lessons from agents"), {("id", "essay")})
        talk = Candidate(item("talk", provider="youtube"), {("id", "talk")})
        judgments = {
            ("blogs", "launch"): judgment(format="release"),
            ("blogs", "essay"): judgment(format="opinion"),
        }
        ctx = RankingContext.build(
            [news, reads], QualityConfig(), {}, {}, {}, 10, judgments=judgments
        )

        lanes = {c.item.external_id: c.item.lane for c in allocate([launch, essay, talk], ctx, NOW)}

        self.assertEqual(lanes, {"launch": "news", "essay": "reads", "talk": "news"})

    def test_the_shortlist_takes_turns_across_lanes_and_respects_its_limit(self) -> None:
        news = Lane(id="news", name="News", slots=1, providers=["hacker_news"])
        reads = Lane(id="reads", name="Reads", slots=1, providers=["blogs"])
        posts = [
            Candidate(item(f"n{i}", provider="hacker_news"), {("id", f"n{i}")}) for i in range(5)
        ]
        blogs = [Candidate(item(f"b{i}"), {("id", f"b{i}")}) for i in range(5)]
        ctx = RankingContext.build([news, reads], QualityConfig(), {}, {}, {}, 10)

        picks = shortlist(posts + blogs, ctx, NOW, per_lane=3, limit=4)

        self.assertEqual(len(picks), 4)
        self.assertEqual(sorted({c.item.provider for c in picks}), ["blogs", "hacker_news"])


class EvidenceSourcesTest(IsolatedAsyncioTestCase):
    async def test_a_discussion_matches_the_article_url_loosely(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {"url": "https://www.example.com/post/", "points": 40, "num_comments": 9},
                        {
                            "url": "https://example.com/post?utm_source=x",
                            "points": 120,
                            "num_comments": 31,
                        },
                        {"url": "https://example.com/other", "points": 999, "num_comments": 1},
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            self.assertEqual(await find_discussion("https://example.com/post", client), (120, 31))

    async def test_channel_subscribers_skip_hidden_counts(self) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {"id": "c1", "statistics": {"subscriberCount": "1500"}},
                        {"id": "c2", "statistics": {"hiddenSubscriberCount": True}},
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            found = await fetch_channel_subscribers(["c1", "c2", "c1"], client, "key")
        self.assertEqual(found, {"c1": 1500})

    def test_transcripts_are_trimmed_and_failures_return_none(self) -> None:
        lines = [SimpleNamespace(text="hello   world"), SimpleNamespace(text="again")]
        with patch("backend.sources.youtube.YouTubeTranscriptApi") as api:
            api.return_value.fetch.return_value = lines
            self.assertEqual(fetch_transcript("v", 9), "hello wor")
            api.return_value.fetch.side_effect = RuntimeError("blocked")
            self.assertIsNone(fetch_transcript("v", 100))


class JudgingRunTest(TestCase):
    def test_a_run_judges_new_items_once_and_records_everything(self) -> None:
        post = item("post", "Building agents in production", snippet="Hard-won lessons.")

        async def fetch_blog(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            return [post]

        verdict = judgment(fit=5, why="Hard-won production lessons.")
        judge = AsyncMock(return_value={("blogs", "post"): verdict})
        others = {
            name: {"enabled": False}
            for name in ("youtube", "arxiv", "substack", "hacker_news", "hf_papers", "github")
        }
        settings = {
            **others,
            "blogs": {
                "custom": [
                    {"id": str(uuid4()), "name": "Mine", "target": "https://example.com/feed"}
                ]
            },
        }
        with (
            TemporaryDirectory() as tmp,
            patch.dict(
                "os.environ",
                {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"), "OPENROUTER_KEY": "test-key"},
            ),
            patch.dict(refresh.FETCHERS, {"blogs": fetch_blog}),
            patch("backend.pipeline.refresh.judge_items", judge),
            patch("backend.pipeline.refresh.find_discussion", AsyncMock(return_value=(80, 12))),
            TestClient(app) as client,
        ):
            run = client.post("/api/feed/runs?discover=false", json=settings)
            self.assertEqual(run.status_code, 200, run.text)
            shown = run.json()["items"][0]
            self.assertEqual(shown["judgment"]["why"], "Hard-won production lessons.")
            self.assertIn("Discussed on Hacker News (80 points)", shown["reasons"])
            self.assertEqual(load_judgments(), {("blogs", "post"): verdict})
            persona = (Path(tmp) / "persona" / "ai-engineering.md").read_text(encoding="utf-8")
            self.assertIn("## What I want", persona)
            self.assertIn("practitioner level", persona)

            # The judgment is cached, so a second run asks the judge about nothing.
            judge.reset_mock()
            client.post("/api/feed/runs?discover=false", json=settings)
            judge.assert_not_awaited()
            archived = client.get("/api/feed/runs").json()[-1]["items"][0]
            self.assertEqual(archived["judgment"]["fit"], 5)


class JudgmentStorageTest(TestCase):
    def test_judgments_round_trip_and_todays_requests_are_counted(self) -> None:
        from backend.llm.gateway import LLMCall

        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            save_judgments({("blogs", "a"): judgment(fit=2)})
            save_judgments({("blogs", "a"): judgment(fit=3)})
            self.assertEqual(load_judgments()[("blogs", "a")].fit, 3)
            now = datetime.now(UTC)
            log_llm_calls(
                "ai-engineering",
                [
                    LLMCall(at=now, model="a/b:free", purpose="judge", ok=True),
                    LLMCall(at=now, model="a/b:free", purpose="judge", ok=False, error="HTTP 429"),
                    LLMCall(at=now - timedelta(days=2), model="a/b:free", purpose="judge", ok=True),
                ],
            )
            self.assertEqual(llm_requests_today(), 2)


class SecondPassTest(IsolatedAsyncioTestCase):
    async def test_items_that_would_be_shown_unread_get_judged_in_a_second_pass(self) -> None:
        lane = Lane(id="all", name="All", slots=1, weights=LaneWeights(quality=1.0))
        ctx = RankingContext.build([lane], QualityConfig(), {}, {}, {}, 10)
        first = Candidate(item("first", "First pick"), {("id", "first")})
        backup = Candidate(item("backup", "Backup"), {("id", "backup")})
        rounds = [
            {("blogs", "first"): judgment(fit=1)},  # the judge rejects the likeliest pick
            {("blogs", "backup"): judgment(fit=5)},
        ]
        judge = AsyncMock(side_effect=rounds)
        run = JudgeRun(Gateway("key", ["a/b:free"], budget=5), "Persona.")

        with (
            patch("backend.pipeline.refresh.judge_items", judge),
            patch("backend.pipeline.refresh.shortlist", return_value=[first]),
            patch("backend.pipeline.refresh.find_discussion", AsyncMock(return_value=None)),
        ):
            async with httpx.AsyncClient() as client:
                await refresh._judge([first, backup], ctx, run, client, NOW)

        self.assertEqual(judge.await_count, 2)
        self.assertEqual([i.external_id for i in judge.await_args_list[1].args[0]], ["backup"])
        self.assertEqual(set(run.new), {("blogs", "first"), ("blogs", "backup")})

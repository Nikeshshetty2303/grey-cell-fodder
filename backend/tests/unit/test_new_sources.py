from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.config.domains import DiscoveryConfig, Lane, LaneWeights, QualityConfig
from backend.main import app
from backend.model.content import ContentItem, ItemSignals
from backend.model.sources import SourceTarget
from backend.pipeline.lanes import RankingContext, allocate
from backend.pipeline.ranking import Candidate
from backend.pipeline.refresh import FETCHERS, load_sources, refresh_feed
from backend.sources.blogs import blog_feed_url, fetch_blog
from backend.sources.github import MAX_RELEASES, fetch_github_releases
from backend.sources.hf_papers import fetch_hf_papers
from backend.storage.run_history import clear_runs, list_runs, save_run
from backend.storage.seen import seen_history

NOW = datetime(2026, 12, 11, tzinfo=UTC)


def target(kind: str = "feed", **kwargs: object) -> SourceTarget:
    return SourceTarget.model_validate(
        {"id": "t", "name": "Source", "kind": kind, "target": "x", **kwargs}
    )


def transport(body: str | bytes | list[object], seen: list[httpx.Request]) -> httpx.MockTransport:
    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if isinstance(body, list):
            return httpx.Response(200, json=body)
        return httpx.Response(200, content=body)

    return httpx.MockTransport(respond)


class HuggingFacePapersTest(IsolatedAsyncioTestCase):
    async def test_the_whole_configured_pool_is_fetched_for_ranking(self) -> None:
        source = next(s for s in load_sources() if s.name == "hf_papers")
        requested: list[int] = []

        async def fetch(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]:
            requested.append(target.fetch_limit)
            return [
                candidate(
                    f"2612.{n:05d}", "Agents", provider="hf_papers", signals={"points": n}
                ).item
                for n in range(1, target.fetch_limit + 1)
            ]

        lane = Lane(id="research", name="Research", slots=4, weights=LaneWeights(engagement=1))
        with (
            patch.dict("os.environ", {"OPENROUTER_KEY": "", "OPENROUTER_API_KEY": ""}),
            patch.dict(FETCHERS, hf_papers=fetch),
        ):
            items, _ = await refresh_feed([source], DiscoveryConfig(), ranking=context(lane))

        self.assertEqual(requested, [40])
        # One target fills at most two places in a lane at this feed size.
        self.assertEqual([item.external_id for item in items], ["2612.00040", "2612.00039"])

    async def test_reads_upvotes_comments_and_the_ai_summary(self) -> None:
        seen: list[httpx.Request] = []
        thumbnail = "https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/2612.00001.png"
        entries = [
            {
                "paper": {
                    "id": "2612.00001",
                    "title": "Evaluating agents",
                    "submittedOnDailyAt": "2026-12-10T08:00:00.000Z",
                    "upvotes": 42,
                    "ai_summary": "A short machine summary.",
                    "summary": "The long abstract.",
                },
                "numComments": 3,
                "thumbnail": thumbnail,
            },
            {
                "paper": {
                    "id": "2612.00002",
                    "title": "An agent benchmark",
                    "publishedAt": "2026-12-09T08:00:00.000Z",
                },
                "thumbnail": "https://[invalid",
            },
            {"paper": {"title": "No identifier"}},
            "not an entry",
        ]
        async with httpx.AsyncClient(transport=transport(entries, seen)) as client:
            items = await fetch_hf_papers(target(fetch_limit=500), client)

        self.assertEqual(seen[0].url.params["limit"], "100")
        self.assertEqual([item.external_id for item in items], ["2612.00001", "2612.00002"])
        paper = items[0]
        self.assertEqual(paper.provider, "hf_papers")
        self.assertEqual(str(paper.cover_url), thumbnail)
        self.assertIsNone(items[1].cover_url)
        self.assertEqual(len(seen), 1)
        self.assertEqual(str(paper.url), "https://huggingface.co/papers/2612.00001")
        self.assertEqual(paper.snippet, "A short machine summary.")
        self.assertEqual(paper.signals, ItemSignals(points=42, comments=3))


RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>Blog</title>
<item><title>Serving models faster</title><link>https://example.com/a</link>
<pubDate>Wed, 10 Dec 2026 10:00:00 GMT</pubDate><description>Notes</description></item>
<item><title>Undated post</title><link>https://example.com/b</link></item>
</channel></rss>"""

ATOM = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>Releases</title>{}</feed>"""
ENTRY = (
    "<entry><id>tag:github.com,2008:Repository/1/{tag}</id><title>{tag}</title>"
    '<link href="https://github.com/o/r/releases/tag/{tag}"/>'
    '<link rel="enclosure" type="image/png" href="https://example.com/{tag}.png"/>'
    "<updated>2026-12-0{day}T10:00:00Z</updated>"
    '<content type="html">Release notes for {tag}</content></entry>'
)


class BlogAndReleaseTest(IsolatedAsyncioTestCase):
    async def test_covers_use_only_the_feed_and_keep_articles_with_bad_images(self) -> None:
        seen: list[httpx.Request] = []
        feed = Path(__file__).parents[1] / "fixtures" / "article_covers.xml"
        async with httpx.AsyncClient(transport=transport(feed.read_bytes(), seen)) as client:
            items = await fetch_blog(target(target="https://example.com/feed.xml"), client)

        self.assertEqual(len(seen), 1)
        self.assertEqual(
            {item.title: str(item.cover_url) if item.cover_url else None for item in items},
            {
                "Cover": "https://example.com/cover.jpeg",
                "Enclosure": "https://cdn.example.com/post.jpg",
                "Media": "https://cdn.example.com/chart.webp",
                "Body": "https://example.com/post/diagram.png?a=1&b=2",
                "Summary": "https://example.com/summary.png",
                "Text only": None,
            },
        )

    async def test_blog_feeds_skip_entries_without_a_date(self) -> None:
        async with httpx.AsyncClient(transport=transport(RSS, [])) as client:
            items = await fetch_blog(target(target="https://example.com/feed.xml"), client)

        self.assertEqual([item.title for item in items], ["Serving models faster"])
        self.assertEqual((items[0].provider, items[0].content_type), ("blogs", "article"))

    async def test_releases_use_the_update_time_and_are_capped_per_repository(self) -> None:
        seen: list[httpx.Request] = []
        entries = "".join(ENTRY.format(tag=f"v1.{day}", day=day) for day in range(1, 6))
        async with httpx.AsyncClient(transport=transport(ATOM.format(entries), seen)) as client:
            items = await fetch_github_releases(
                target(name="vLLM", target="vllm-project/vllm", fetch_limit=30), client
            )

        self.assertEqual(seen[0].url.path, "/vllm-project/vllm/releases.atom")
        self.assertEqual(len(items), MAX_RELEASES)
        self.assertEqual(items[0].title, "vLLM v1.5 released")
        self.assertEqual(items[0].content_type, "repository")
        self.assertEqual(items[0].snippet, "Release notes for v1.5")
        self.assertEqual(str(items[0].cover_url), "https://example.com/v1.5.png")
        self.assertEqual(len(seen), 1)
        self.assertGreater(items[0].published_at, items[1].published_at)

    async def test_a_repository_must_look_like_owner_slash_name(self) -> None:
        async with httpx.AsyncClient(transport=transport(b"", [])) as client:
            for bad in ["vllm", "../etc/passwd", "a/b/c", "owner/na me"]:
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    await fetch_github_releases(target(target=bad), client)


class FeedAddressTest(TestCase):
    def test_only_public_https_feeds_are_accepted(self) -> None:
        self.assertEqual(
            blog_feed_url("https://example.com/feed.xml"), "https://example.com/feed.xml"
        )
        for bad in [
            "http://example.com/feed.xml",
            "https://127.0.0.1/feed",
            "https://localhost/feed",
            "https://intranet/feed",
            "https://printer.local/feed",
            "https://user:secret@example.com/feed",
            "https://example.com:8443/feed",
            "feed.xml",
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                blog_feed_url(bad)


def candidate(
    external_id: str,
    title: str,
    *,
    provider: str = "blogs",
    targets: set[str] | None = None,
    **kwargs: object,
) -> Candidate:
    item = ContentItem.model_validate(
        {
            "provider": provider,
            "external_id": external_id,
            "content_type": "paper" if provider in ("arxiv", "hf_papers") else "article",
            "title": title,
            "url": f"https://example.com/{external_id}",
            "published_at": NOW - timedelta(days=0.5),
            **kwargs,
        }
    )
    return Candidate(item, {("id", external_id)}, targets=targets or set())


def context(lane: Lane, curated: frozenset[str] = frozenset()) -> RankingContext:
    quality = QualityConfig(anchors=["agents", "evals"])
    return RankingContext.build(
        [lane], quality, {"Agents": ["agents"]}, {}, {"pool": "Lab blog", "me": "Me"}, 10, curated
    )


class CuratedPoolTest(TestCase):
    lane = Lane(id="all", name="All", slots=10, min_relevance=0.25, weights=LaneWeights(trust=1.0))

    def test_a_curated_source_faces_the_gates_and_says_where_it_came_from(self) -> None:
        on_topic = candidate("on", "New ideas for agents", targets={"pool"})
        off_topic = candidate("off", "A new GPU for gaming", targets={"pool"})

        selected = allocate(
            [on_topic, off_topic], context(self.lane, curated=frozenset({"pool"})), NOW
        )

        self.assertEqual([c.item.title for c in selected], ["New ideas for agents"])
        self.assertEqual(selected[0].item.reasons[0], "From Lab blog")

    def test_a_lab_blog_is_judged_by_its_title_not_its_description(self) -> None:
        promo = candidate(
            "promo",
            "Investing in our city",
            targets={"pool"},
            snippet="We build AI agents for all.",
        )
        on_topic = candidate("topic", "Better evals for agents", targets={"pool"})

        selected = allocate([promo, on_topic], context(self.lane, curated=frozenset({"pool"})), NOW)

        self.assertEqual([c.item.external_id for c in selected], ["topic"])

    def test_a_curated_item_clears_the_relevance_floor_without_a_topic_match(self) -> None:
        plain = candidate("plain", "Better evals in practice", targets={"pool"})
        found = candidate("found", "Better evals in practice")

        selected = allocate([plain, found], context(self.lane, curated=frozenset({"pool"})), NOW)

        # Discoveries need a topic match for this lane. A curated pick starts with some.
        self.assertEqual([c.item.external_id for c in selected], ["plain"])

    def test_a_followed_source_is_not_treated_as_a_pool(self) -> None:
        mine = candidate("mine", "A quiet weekend", targets={"me"})

        selected = allocate([mine], context(self.lane, curated=frozenset({"pool"})), NOW)

        self.assertEqual(selected[0].item.reasons[0], "You follow Me")

    def test_one_paper_from_arxiv_and_hugging_face_appears_once_with_its_upvotes(self) -> None:
        lane = Lane(id="r", name="Research", slots=5, weights=LaneWeights(relevance=1.0))
        arxiv = candidate("http://arxiv.org/abs/2612.00001v1", "Agents evals", provider="arxiv")
        hugging = candidate(
            "2612.00001",
            "Agents evals",
            provider="hf_papers",
            targets={"pool"},
            signals={"points": 42},
        )
        other = candidate("2612.00002", "Other agents paper", provider="arxiv")

        selected = allocate(
            [arxiv, hugging, other], context(lane, curated=frozenset({"pool"})), NOW
        )

        self.assertCountEqual(
            [(c.item.provider, c.item.external_id) for c in selected],
            [("hf_papers", "2612.00001"), ("arxiv", "2612.00002")],
        )
        hugging_item = next(c.item for c in selected if c.item.provider == "hf_papers")
        self.assertIn("42 upvotes on Hugging Face", hugging_item.reasons)


class PaperHistoryTest(TestCase):
    def setUp(self) -> None:
        tmp = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.db")}))
        self.lane = Lane(id="research", name="Research", slots=4)
        self.arxiv = candidate("http://arxiv.org/abs/2612.00001v1", "Agents", provider="arxiv")
        self.hf = candidate("2612.00001", "Agents", provider="hf_papers")
        self.revised = candidate(
            "opaque", "Agents", provider="arxiv", url="https://arxiv.org/pdf/2612.00001v3.pdf"
        )

    def test_opened_paper_stays_hidden_on_both_providers_after_history_clear(self) -> None:
        domain = "ai-engineering"
        run = save_run(domain, False, {}, [self.hf.item])
        with TestClient(app) as client:
            client.post(
                "/api/feed/feedback",
                json={
                    "id": str(uuid4()),
                    "run_id": run.id,
                    "action": "open",
                    "surface": "feed",
                    "item": self.hf.item.model_dump(mode="json"),
                    "position": 1,
                },
            ).raise_for_status()
        clear_runs(domain)
        ctx = context(self.lane)
        ctx.history = seen_history(domain)
        other = candidate("2612.00002", "Other agents", provider="arxiv")
        article = candidate("2612.00001", "Agents", provider="blogs")
        pool = [self.arxiv, self.hf, self.revised, other, article]
        self.assertEqual(allocate(pool, ctx, NOW), [other, article])
        ctx.history = seen_history("other-domain")
        self.assertEqual(allocate([self.arxiv], ctx, NOW), [self.arxiv])

    def test_versions_share_distinct_days_and_new_badges_but_keep_archive_ids(self) -> None:
        copies = [self.arxiv, self.hf, self.revised]
        for index, copy in enumerate(copies):
            with patch("backend.storage.run_history.datetime") as clock:
                clock.now.return_value = NOW + timedelta(days=index // 2)
                save_run("demo", False, {}, [copy.item])
        ctx = context(self.lane)
        ctx.history = seen_history("demo")
        self.assertEqual([info.shown for info in ctx.history.values()], [2])
        self.assertEqual(allocate([self.hf], ctx, NOW), [self.hf])
        ctx.quality.max_repeat_views = 2
        self.assertEqual(allocate([self.hf, self.arxiv], ctx, NOW), [])
        archived = [run.items[0] for run in reversed(list_runs("demo"))]
        self.assertFalse(any(item.is_new for item in archived))
        self.assertEqual(
            [item.external_id for item in archived], [c.item.external_id for c in copies]
        )


class CustomTargetTest(TestCase):
    def test_new_providers_validate_the_targets_a_reader_adds(self) -> None:
        def preferences(provider: str, address: str) -> dict[str, object]:
            custom = [{"id": str(uuid4()), "name": "Mine", "target": address}]
            return {"revision": 0, "providers": {provider: {"custom": custom}}}

        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            put = client.put
            self.assertEqual(
                put(
                    "/api/feed/preferences", json=preferences("blogs", "http://x.com/f")
                ).status_code,
                422,
            )
            self.assertEqual(
                put("/api/feed/preferences", json=preferences("github", "not a repo")).status_code,
                422,
            )
            self.assertEqual(
                put("/api/feed/preferences", json=preferences("hf_papers", "daily")).status_code,
                422,
            )
            accepted = put(
                "/api/feed/preferences", json=preferences("blogs", "https://example.com/feed")
            )
            self.assertEqual(accepted.status_code, 200, accepted.text)
            second = {
                **preferences("github", "owner/name"),
                "revision": accepted.json()["revision"],
            }
            self.assertEqual(put("/api/feed/preferences", json=second).status_code, 200)

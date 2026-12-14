from datetime import UTC, datetime, timedelta
from unittest import TestCase

from pydantic import HttpUrl

from backend.config.domains import Lane, LaneWeights, QualityConfig
from backend.model.content import ContentItem, ItemSignals, YouTubeStatistics
from backend.model.history import SeenInfo
from backend.model.judgment import Judgment
from backend.model.sources import ContentType, Provider
from backend.pipeline.lanes import RankingContext, _raw_engagement, allocate, shortlist
from backend.pipeline.ranking import Candidate

NOW = datetime(2026, 12, 11, tzinfo=UTC)


def candidate(
    external_id: str,
    title: str,
    *,
    provider: Provider = "hacker_news",
    content_type: ContentType = "post",
    days: float = 0.1,
    followed: str | None = None,
    snippet: str | None = None,
    signals: ItemSignals | None = None,
    views: int | None = None,
    likes: int | None = None,
) -> Candidate:
    item = ContentItem(
        provider=provider,
        external_id=external_id,
        content_type=content_type,
        title=title,
        url=HttpUrl(f"https://example.com/{external_id}"),
        published_at=NOW - timedelta(days=days),
        snippet=snippet,
        signals=signals,
        youtube_statistics=(
            YouTubeStatistics(view_count=views, like_count=likes) if views is not None else None
        ),
    )
    return Candidate(item, {("id", external_id)}, targets={followed} if followed else set())


def lane(lane_id: str, slots: int, **kwargs: object) -> Lane:
    weights = kwargs.pop("weights", LaneWeights(relevance=1.0, freshness=0.5, trust=0.5))
    return Lane.model_validate(
        {"id": lane_id, "name": lane_id.title(), "slots": slots, "weights": weights, **kwargs}
    )


def context(
    lanes: list[Lane],
    quality: QualityConfig | None = None,
    topics: dict[str, list[str]] | None = None,
    history: dict[tuple[str, str], SeenInfo] | None = None,
    names: dict[str, str] | None = None,
) -> RankingContext:
    return RankingContext.build(
        lanes, quality or QualityConfig(), topics or {}, history or {}, names or {}, 10
    )


def titles(selected: list[Candidate]) -> list[str]:
    return [c.item.title for c in selected]


class GateTest(TestCase):
    def test_discoveries_must_pass_every_gate_but_followed_items_are_only_penalised(self) -> None:
        quality = QualityConfig(
            anchors=["agents"],
            negatives=["crypto"],
            hype_patterns=[r"\binsane\b", r"!!"],
            hype_drop=0.5,
        )
        candidates = [
            candidate("ok", "Building agents in production"),
            candidate("off", "A chess engine in Rust"),
            candidate("blocked", "Agents and crypto"),
            candidate("hype", "Insane agents!!"),
            candidate("vlog", "Weekend vlog", followed="creator"),
        ]

        selected = allocate(candidates, context([lane("feed", 10)], quality), NOW)

        self.assertCountEqual(titles(selected), ["Building agents in production", "Weekend vlog"])

    def test_anchor_misses_wait_for_the_judge_instead_of_being_dropped(self) -> None:
        quality = QualityConfig(anchors=["agents"], negatives=["crypto"])
        ctx = context([lane("feed", 10, max_age_days=30)], quality)
        ctx.curated = frozenset({"lab"})
        ctx.judging = True
        fresh = candidate("fresh", "When does a swarm help", followed="lab")
        found = candidate("found", "A chess engine in Rust", days=1)
        old = candidate("old", "An older swarm post", followed="lab", days=60)
        blocked = candidate("blocked", "Swarms and crypto", followed="lab")
        pool = [fresh, found, old, blocked]

        self.assertEqual(shortlist(pool, ctx, NOW), [fresh, found])
        self.assertEqual(allocate(pool, ctx, NOW), [])

        ctx.judgments[("hacker_news", "fresh")] = Judgment(
            fit=5,
            depth="practitioner",
            substance=4,
            hype=0,
            vendor_pitch=False,
            format="opinion",
            why="Worth reading.",
        )
        self.assertEqual(allocate(pool, ctx, NOW), [fresh])

        ctx.judging = False
        ctx.judgments.clear()
        self.assertEqual(shortlist(pool, ctx, NOW), [])

    def test_video_floor_applies_before_judging_and_selection_even_on_large_channels(self) -> None:
        ctx = context([lane("feed", 10)], QualityConfig(min_video_views=500))
        for followed in (None, "creator"):
            for views in (None, 0, 36, 499, 500, 501):
                with self.subTest(followed=followed, views=views):
                    video = candidate(
                        "clip",
                        "AI agents",
                        provider="youtube",
                        content_type="video",
                        days=0.2,
                        views=views,
                        followed=followed,
                        signals=ItemSignals(subscribers=1_100_000),
                    )
                    expected = [video] if views is not None and views >= 500 else []
                    self.assertEqual(shortlist([video], ctx, NOW), expected)
                    self.assertEqual(allocate([video], ctx, NOW), expected)

    def test_negative_terms_in_a_long_description_do_not_block_an_item(self) -> None:
        quality = QualityConfig(negatives=["crypto"])
        talk = candidate("talk", "Serving models", snippet="We cover crypto exchanges briefly.")

        self.assertEqual(
            titles(allocate([talk], context([lane("feed", 5)], quality), NOW)),
            ["Serving models"],
        )

    def test_shorts_and_short_videos_are_dropped_unless_the_length_is_unknown(self) -> None:
        quality = QualityConfig(min_video_seconds=240)
        clip = candidate(
            "clip", "Quick tip", provider="youtube", signals=ItemSignals(duration_seconds=59)
        )
        tagged = candidate("tag", "Quick tip #shorts", provider="youtube")
        talk = candidate(
            "talk", "A long talk", provider="youtube", signals=ItemSignals(duration_seconds=1800)
        )
        unknown = candidate("unknown", "Unknown length", provider="youtube")

        selected = allocate(
            [clip, tagged, talk, unknown], context([lane("feed", 10)], quality), NOW
        )

        self.assertCountEqual(titles(selected), ["A long talk", "Unknown length"])

    def test_view_floor_is_configurable_and_only_applies_to_youtube(self) -> None:
        quality = QualityConfig(min_video_views=500)

        def video(key: str, views: int, days: float, followed: str | None = None) -> Candidate:
            return candidate(
                key,
                key,
                provider="youtube",
                content_type="video",
                days=days,
                followed=followed,
                views=views,
            )

        candidates = [
            video("popular", 9000, 10),
            video("ignored", 40, 10),
            video("brand-new", 3, 0.2),
            video("followed", 12, 10, followed="creator"),
        ]

        selected = allocate(candidates, context([lane("feed", 10)], quality), NOW)

        self.assertEqual(titles(selected), ["popular"])
        post = candidate("news", "AI news")
        self.assertEqual(allocate([post], context([lane("feed", 1)], quality), NOW), [post])
        self.assertEqual(len(allocate(candidates, context([lane("feed", 10)]), NOW)), 4)

    def test_only_shorts_and_clips_under_a_minute_are_dropped(self) -> None:
        quality = QualityConfig(min_video_seconds=60)

        def video(key: str, seconds: int, title: str = "") -> Candidate:
            return candidate(
                key,
                title or key,
                provider="youtube",
                content_type="video",
                signals=ItemSignals(duration_seconds=seconds),
            )

        candidates = [
            video("clip", 30),
            video("quick-explainer", 150),
            video("talk", 1800),
            video("tagged", 600, title="A short #shorts upload"),
        ]

        selected = allocate(candidates, context([lane("feed", 10)], quality), NOW)

        self.assertCountEqual(titles(selected), ["quick-explainer", "talk"])

    def test_opened_and_over_shown_items_do_not_return_and_repeats_rank_lower(self) -> None:
        history = {
            ("hacker_news", "read"): SeenInfo(shown=1, consumed=True),
            ("hacker_news", "stale"): SeenInfo(shown=3),
            ("hacker_news", "again"): SeenInfo(shown=1),
        }
        candidates = [candidate(key, key) for key in ["read", "stale", "again", "fresh"]]

        selected = allocate(candidates, context([lane("feed", 10)], history=history), NOW)

        self.assertEqual(titles(selected), ["fresh", "again"])


class AllocationTest(TestCase):
    def test_point_rates_and_totals_rank_stories_differently(self) -> None:
        old = candidate("old", "Older", days=10, signals=ItemSignals(points=100))
        fresh = candidate("fresh", "Fresh", days=1, signals=ItemSignals(points=50))
        weights = LaneWeights(engagement=1.0)
        news = context([lane("news", 2, weights=weights)])
        evergreen = context([lane("learn", 2, weights=weights, engagement_basis="total")])

        self.assertEqual(titles(allocate([old, fresh], news, NOW)), ["Fresh", "Older"])
        self.assertEqual(titles(allocate([old, fresh], evergreen, NOW)), ["Older", "Fresh"])
        self.assertEqual(_raw_engagement(old.item, NOW), (10.0, 100.0, None))

    def test_points_use_elapsed_days_with_a_one_day_floor(self) -> None:
        for signal in (ItemSignals(points=60), ItemSignals(discussion_points=60)):
            for days, rate in ((2.5, 24), (1, 60), (0.1, 60), (0, 60)):
                with self.subTest(signal=signal, days=days):
                    entry = candidate("post", "Post", signals=signal, days=days)
                    self.assertEqual(_raw_engagement(entry.item, NOW), (rate, 60, None))

    def test_the_scarcest_lane_fills_first(self) -> None:
        research = lane("research", 1, providers=["arxiv"])
        general = lane("general", 2)
        paper = candidate("paper", "A paper", provider="arxiv", content_type="paper")
        posts = [candidate(f"post-{i}", f"Post {i}") for i in range(3)]

        selected = allocate([paper, *posts], context([general, research]), NOW)

        by_lane = {c.item.title: c.item.lane for c in selected}
        self.assertEqual(by_lane["A paper"], "research")
        self.assertEqual(sum(1 for value in by_lane.values() if value == "general"), 2)
        # Results follow the profile's lane order, not the fill order.
        self.assertEqual([c.item.lane for c in selected][:2], ["general", "general"])

    def test_while_judging_unread_discoveries_only_top_a_lane_up_to_its_minimum(self) -> None:
        followed = [candidate(f"f{i}", f"Followed {i}", followed=f"t{i}") for i in range(2)]
        found = [candidate(f"d{i}", f"Found {i}") for i in range(5)]
        ctx = context([lane("feed", 5, min_slots=3)])
        ctx.judging = True

        selected = allocate(followed + found, ctx, NOW)

        self.assertEqual(sum(1 for c in selected if c.targets), 2)
        self.assertEqual(len(selected), 3)

    def test_unread_items_without_topic_words_still_reach_the_judge(self) -> None:
        paper = candidate("p", "A new result", provider="arxiv", content_type="paper")
        ctx = context([lane("research", 4, min_relevance=0.5)], topics={"Agents": ["agents"]})

        self.assertEqual(allocate([paper], ctx, NOW), [])
        self.assertEqual(shortlist([paper], ctx, NOW), [paper])

    def test_a_lane_maximum_grows_with_the_feed_size(self) -> None:
        posts = [candidate(f"p{i}", f"Post {i}") for i in range(10)]
        small = RankingContext.build([lane("feed", 3)], QualityConfig(), {}, {}, {}, 20)
        large = RankingContext.build([lane("feed", 3)], QualityConfig(), {}, {}, {}, 40)

        self.assertEqual(len(allocate(posts, small, NOW)), 3)
        self.assertEqual(len(allocate(posts, large, NOW)), 6)

    def test_a_lane_never_shows_items_older_than_its_maximum_age(self) -> None:
        recent = candidate("new", "New", days=3)
        old = candidate("old", "Old", days=200, followed="author")

        selected = allocate([recent, old], context([lane("latest", 5, max_age_days=14)]), NOW)

        self.assertEqual(titles(selected), ["New"])

    def test_one_followed_source_cannot_fill_a_lane(self) -> None:
        posts = [candidate(f"p{i}", f"Post {i}", followed="author") for i in range(5)]

        selected = allocate(posts, context([lane("feed", 5, max_per_target=2)]), NOW)

        self.assertEqual(len(selected), 2)

    def test_each_pick_from_a_provider_makes_the_next_one_cost_more(self) -> None:
        stories = [candidate(f"h{i}", f"Story {i}", days=0.1) for i in range(3)]
        posts = [
            candidate(f"b{i}", f"Post {i}", provider="blogs", content_type="article", days=0.3)
            for i in range(3)
        ]

        selected = allocate(stories + posts, context([lane("feed", 4)]), NOW)

        self.assertEqual(
            sorted(c.item.provider for c in selected), ["blogs"] * 2 + ["hacker_news"] * 2
        )

    def test_a_source_weight_moves_its_items_up_or_down(self) -> None:
        story = candidate("h", "Story", days=0.1)
        post = candidate("b", "Post", provider="blogs", content_type="article", days=0.1)
        ctx = RankingContext.build(
            [lane("feed", 1)], QualityConfig(), {}, {}, {}, 20, source_weights={"blogs": "more"}
        )

        self.assertEqual(titles(allocate([story, post], ctx, NOW)), ["Post"])

    def test_discoveries_need_the_lane_minimum_relevance_but_followed_items_do_not(self) -> None:
        topics = {"Agents": ["agents"]}
        strict = lane("strict", 5, min_relevance=0.5)
        candidates = [
            candidate("on", "Agents at scale"),
            candidate("off", "Something else"),
            candidate("mine", "Something else too", followed="creator"),
        ]

        selected = allocate(candidates, context([strict], topics=topics), NOW)

        self.assertCountEqual(titles(selected), ["Agents at scale", "Something else too"])

    def test_reasons_say_why_an_item_was_chosen(self) -> None:
        topics = {"Context Engineering": ["context engineering"]}
        followed = candidate(
            "f",
            "Context engineering in practice",
            followed="lambert",
            provider="substack",
            content_type="article",
        )
        points = candidate(
            "h", "Context engineering notes", signals=ItemSignals(points=412, comments=88)
        )

        selected = allocate(
            [followed, points],
            context([lane("feed", 5)], topics=topics, names={"lambert": "Nathan Lambert"}),
            NOW,
        )

        reasons = {c.item.title: c.item.reasons for c in selected}
        self.assertEqual(
            reasons["Context engineering in practice"],
            ["You follow Nathan Lambert", "Covers Context Engineering"],
        )
        self.assertEqual(
            reasons["Context engineering notes"],
            ["Discovery", "412 points on Hacker News", "Covers Context Engineering"],
        )

    def test_a_news_lane_rewards_the_daily_rate_and_an_evergreen_lane_the_total(self) -> None:
        classic = candidate(
            "classic",
            "Classic course",
            provider="youtube",
            content_type="video",
            days=40,
            views=100_000,
            likes=4_000,
        )
        fresh = candidate(
            "fresh",
            "Fresh explainer",
            provider="youtube",
            content_type="video",
            days=1,
            views=5_000,
            likes=100,
        )
        weights = LaneWeights(engagement=1.0)

        news = allocate([classic, fresh], context([lane("n", 2, weights=weights)]), NOW)
        evergreen = allocate(
            [classic, fresh],
            context([lane("e", 2, weights=weights, engagement_basis="total")]),
            NOW,
        )

        self.assertEqual(titles(news), ["Fresh explainer", "Classic course"])
        self.assertEqual(titles(evergreen), ["Classic course", "Fresh explainer"])

    def test_the_like_ratio_separates_videos_with_the_same_audience(self) -> None:
        loved = candidate(
            "loved", "Loved", provider="youtube", content_type="video", views=50_000, likes=3_000
        )
        meh = candidate(
            "meh", "Meh", provider="youtube", content_type="video", views=50_000, likes=200
        )
        lane_ = lane("e", 2, weights=LaneWeights(engagement=1.0), engagement_basis="total")

        selected = allocate([meh, loved], context([lane_]), NOW)

        self.assertEqual(titles(selected), ["Loved", "Meh"])

    def test_engagement_is_ranked_within_each_provider(self) -> None:
        weights = LaneWeights(engagement=1.0)
        posts = [
            candidate("low", "Low", signals=ItemSignals(points=25)),
            candidate("high", "High", signals=ItemSignals(points=900)),
            candidate("mid", "Mid", signals=ItemSignals(points=200)),
        ]

        selected = allocate(posts, context([lane("feed", 3, weights=weights)]), NOW)

        self.assertEqual(titles(selected), ["High", "Mid", "Low"])


class OtherDomainTest(TestCase):
    def test_a_different_domain_needs_only_configuration(self) -> None:
        # Nothing here is specific to AI: another domain brings its own lanes and terms.
        happening = lane(
            "happening",
            1,
            providers=["substack"],
            half_life_days=2,
            weights=LaneWeights(freshness=1.0, relevance=0.3),
        )
        essays = lane(
            "essays",
            1,
            content_types=["article"],
            half_life_days=365,
            cues=["essay", "history"],
            weights=LaneWeights(cue=1.0, relevance=0.3),
        )
        topics = {"Art": ["gallery", "brutalism"]}
        opening = candidate(
            "open",
            "Gallery opening this weekend",
            provider="substack",
            content_type="article",
            days=0.2,
        )
        history = candidate(
            "hist",
            "An essay on the history of brutalism",
            provider="substack",
            content_type="article",
            days=200,
        )

        selected = allocate([history, opening], context([happening, essays], topics=topics), NOW)

        self.assertEqual(
            {c.item.title: c.item.lane for c in selected},
            {
                "Gallery opening this weekend": "happening",
                "An essay on the history of brutalism": "essays",
            },
        )

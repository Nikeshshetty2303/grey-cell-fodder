from unittest import TestCase
from uuid import UUID

from backend.api.feed import CustomTarget, ProviderSettings, configure_sources
from backend.config.domains import DEFAULT_DOMAIN, DomainProfile, load_domains
from backend.model.sources import Source
from backend.pipeline.quality import hype_score
from backend.pipeline.refresh import load_sources


class DomainProfileTest(TestCase):
    def test_default_profile_uses_broad_searches_only_for_discovery(self) -> None:
        profile = load_domains()[DEFAULT_DOMAIN]
        sources: dict[str, Source] = {s.name: s for s in load_sources(profile)}

        self.assertEqual(
            set(sources),
            {"youtube", "arxiv", "substack", "hacker_news", "hf_papers", "blogs", "github"},
        )
        # The reader adds people to follow. Only the pre-vetted pools ship with targets.
        for name in ("youtube", "arxiv", "substack", "hacker_news"):
            self.assertEqual(sources[name].targets, [])
        for name in ("hf_papers", "blogs", "github"):
            self.assertTrue(sources[name].targets)
            self.assertTrue(all(target.curated for target in sources[name].targets))
        hacker_news = [(q.topic, q.query) for q in profile.discovery.queries["hacker_news"]]
        self.assertIn(("Harness Engineering", "agent harness"), hacker_news)
        arxiv = profile.discovery.queries["arxiv"][0].query
        self.assertIn("(cat:cs.AI OR cat:cs.CL OR cat:cs.LG)", arxiv)
        self.assertIn('abs:"agent harness"', arxiv)
        self.assertIn("AI Agents", profile.discovery.topics)

    def test_default_quality_gates_drop_headlines_written_for_clicks_but_keep_real_titles(
        self,
    ) -> None:
        quality = load_domains()[DEFAULT_DOMAIN].quality
        clicks = [
            "Stop Building AI Agents. One Folder Helped Me Make $753,000 in 3 Months",
            "This INSANE model just dropped!!",
        ]
        real = [
            "Build a Coding Agent Harness From an Empty Loop",
            "I deleted 90% of my harness (And It Got Better)",
            "Amazon Just Dropped an Open-Source AI 10x Faster Than Opus",
            "How Coding Agents Work: SWE-agent & Claude Code | Stanford CS329Z",
        ]

        for title in clicks:
            self.assertGreaterEqual(hype_score(title, quality.hype_patterns), quality.hype_drop)
        for title in real:
            self.assertLess(hype_score(title, quality.hype_patterns), quality.hype_drop)

    def test_default_lanes_cover_the_four_reading_intents_with_unique_ids(self) -> None:
        lanes = load_domains()[DEFAULT_DOMAIN].lanes

        self.assertEqual([lane.id for lane in lanes], ["latest", "learn", "research", "read"])
        self.assertTrue(all(lane.max_age_days for lane in lanes if lane.id != "learn"))

    def test_a_provider_without_defaults_accepts_a_user_target(self) -> None:
        profile = DomainProfile(name="Example", targets={})
        custom = CustomTarget(
            id=UUID("00000000-0000-4000-8000-000000000001"),
            name="Example channel",
            target="@ExampleChannel",
        )
        sources = configure_sources(
            {"youtube": ProviderSettings(display_limit=4, custom=[custom])}, profile
        )
        youtube = next(source for source in sources if source.name == "youtube")

        self.assertEqual([target.target for target in youtube.targets], ["@ExampleChannel"])
        # A limit saved before ADR 0035 becomes a weight.
        self.assertEqual(youtube.weight, "less")
        self.assertEqual(sum(len(source.targets) for source in sources), 1)
        self.assertFalse(profile.discovery.queries)

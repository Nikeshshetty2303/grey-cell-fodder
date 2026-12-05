from unittest import TestCase
from uuid import UUID

from backend.api.feed import CustomTarget, ProviderSettings, configure_sources
from backend.config.domains import DEFAULT_DOMAIN, DomainProfile, load_domains
from backend.pipeline.refresh import load_sources


class DomainProfileTest(TestCase):
    def test_default_profile_uses_broad_searches_only_for_discovery(self) -> None:
        profile = load_domains()[DEFAULT_DOMAIN]
        targets = load_sources(profile)

        self.assertEqual(
            {source.name for source in targets}, {"youtube", "arxiv", "substack", "hacker_news"}
        )
        self.assertFalse(any(source.targets for source in targets))
        self.assertIn("LLM", profile.discovery.queries["hacker_news"].values())
        self.assertIn("cat:cs.AI OR cat:cs.LG", profile.discovery.queries["arxiv"].values())
        self.assertIn("AI agents", profile.discovery.topics)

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
        self.assertEqual(youtube.display_limit, 4)
        self.assertEqual(sum(len(source.targets) for source in sources), 1)
        self.assertFalse(profile.discovery.queries)

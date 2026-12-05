from datetime import UTC, datetime, timedelta
from unittest import TestCase

from pydantic import HttpUrl

from backend.model.content import ContentItem
from backend.pipeline.ranking import matching_topics, select_provider_items

NOW = datetime(2026, 12, 5, tzinfo=UTC)
TOPICS = {"Model inference": ["inference", "kv cache"], "AI agents": ["ai agents"]}


def make_item(identifier: str, title: str, days: float = 0) -> ContentItem:
    return ContentItem(
        provider="hacker_news",
        external_id=identifier,
        content_type="post",
        title=title,
        url=HttpUrl(f"https://example.com/{identifier}"),
        published_at=NOW - timedelta(days=days),
    )


class DiscoveryTest(TestCase):
    def test_matches_complete_words_and_punctuation(self) -> None:
        self.assertEqual(
            matching_topics("An inference-free KV-cache.", TOPICS), {"Model inference"}
        )
        self.assertEqual(matching_topics("Interference and aicache", TOPICS), set())

    def test_topic_match_can_outrank_a_newer_item(self) -> None:
        latest = make_item("latest", "A new release")
        discovery = make_item("inference", "Inference improvements", days=0.25)

        ranked, coverage = select_provider_items(
            [("saved", [latest])], [(discovery, "AI engineering")], TOPICS, NOW, 2
        )

        self.assertEqual([row.item.external_id for row in ranked], ["inference", "latest"])
        self.assertEqual(ranked[0].item.discovery_topic, "Model inference")
        self.assertEqual(coverage, (1, 1))

    def test_saved_target_wins_on_duplicates(self) -> None:
        usual = make_item("saved", "A saved story")
        duplicate_url = usual.model_copy(update={"external_id": "also-saved"})
        ranked, _ = select_provider_items(
            [("followed", [usual])],
            [(usual, "AI agents"), (duplicate_url, "AI agents")],
            TOPICS,
            NOW,
            10,
        )

        self.assertEqual([row.item for row in ranked], [usual])
        self.assertIsNone(ranked[0].item.discovery_topic)

    def test_discovered_items_share_provider_limit_without_separate_quota(self) -> None:
        usual = [make_item(f"usual-{i}", "A saved story", days=2) for i in range(7)]
        discoveries = [
            (make_item(f"discovery-{i}", "Inference"), "Model inference") for i in range(5)
        ]

        ranked, coverage = select_provider_items([("followed", usual)], discoveries, TOPICS, NOW, 6)

        self.assertEqual(len(ranked), 6)
        self.assertEqual(sum(row.item.discovery_topic is not None for row in ranked), 5)
        self.assertEqual(coverage, (1, 1))

    def test_discovery_only_provider_still_has_a_limit(self) -> None:
        discoveries = [(make_item(str(i), "Inference"), "Model inference") for i in range(5)]

        ranked, coverage = select_provider_items([], discoveries, TOPICS, NOW, 2)

        self.assertEqual(len(ranked), 2)
        self.assertEqual(coverage, (0, 0))

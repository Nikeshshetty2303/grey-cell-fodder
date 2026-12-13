from datetime import UTC, datetime, timedelta
from unittest import TestCase

from pydantic import HttpUrl

from backend.model.content import ContentItem
from backend.pipeline.ranking import matching_topics, merge_candidates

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
    def test_terms_and_titles_use_the_same_word_boundaries(self) -> None:
        topics = {"Release": ["Open-weight  model"], "Empty": ["---", "  "]}
        for title in ("Open-weight model", "OPEN WEIGHT MODEL", "open_weight—model!"):
            self.assertEqual(matching_topics(title, topics), {"Release"})
        for title in ("open weight models", "reopen-weight model", "---", ""):
            self.assertEqual(matching_topics(title, topics), set())

    def test_matches_complete_words_and_punctuation(self) -> None:
        self.assertEqual(
            matching_topics("An inference-free KV-cache.", TOPICS), {"Model inference"}
        )
        self.assertEqual(matching_topics("Interference and aicache", TOPICS), set())

    def test_a_discovery_is_labelled_with_the_topic_it_matches(self) -> None:
        discovery = make_item("inference", "Inference improvements", days=0.25)
        saved = make_item("latest", "A new release")

        merged = merge_candidates([("saved", [saved])], [(discovery, "AI engineering")], TOPICS)

        by_id = {candidate.item.external_id: candidate for candidate in merged}
        self.assertEqual(by_id["inference"].item.discovery_topic, "Model inference")
        self.assertIsNone(by_id["latest"].item.discovery_topic)

    def test_saved_target_wins_on_duplicates(self) -> None:
        usual = make_item("saved", "A saved story")
        duplicate_url = usual.model_copy(update={"external_id": "also-saved"})

        merged = merge_candidates(
            [("followed", [usual])],
            [(usual, "AI agents"), (duplicate_url, "AI agents")],
            TOPICS,
        )

        self.assertEqual([candidate.item for candidate in merged], [usual])
        self.assertIsNone(merged[0].item.discovery_topic)

    def test_nothing_is_cut_and_a_shared_item_keeps_every_target(self) -> None:
        shared = make_item("shared", "A shared story")
        one = [make_item(f"a{i}", "story") for i in range(30)]
        two = [make_item(f"b{i}", "story") for i in range(30)]

        merged = merge_candidates([("one", [*one, shared]), ("two", [*two, shared])], [], TOPICS)

        self.assertEqual(len(merged), 61)
        kept = next(c for c in merged if c.item.external_id == "shared")
        self.assertEqual(kept.targets, {"one", "two"})

    def test_search_positions_are_kept_for_discoveries_only(self) -> None:
        found = [(make_item(f"d{i}", "Inference"), "Model inference") for i in range(3)]

        merged = merge_candidates(
            [("followed", [make_item("u", "A story")])],
            found,
            TOPICS,
            preserve_discovery_order=True,
        )

        self.assertEqual([c.discovery_position for c in merged], [None, 1, 2, 3])

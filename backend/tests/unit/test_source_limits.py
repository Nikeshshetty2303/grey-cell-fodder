from collections import Counter
from datetime import UTC, datetime, timedelta
from unittest import TestCase

from pydantic import HttpUrl

from backend.model.content import ContentItem
from backend.pipeline.ranking import select_provider_items

NOW = datetime(2026, 12, 5, 1, tzinfo=UTC)


def batch(name: str, count: int, offset: int = 0) -> list[ContentItem]:
    return [
        ContentItem(
            provider="hacker_news",
            external_id=f"{name}-{index}",
            content_type="post",
            title=name,
            url=HttpUrl(f"https://example.com/{name}/{index}"),
            published_at=datetime(2026, 12, 5, tzinfo=UTC) + timedelta(minutes=offset - index),
        )
        for index in range(count)
    ]


class SourceLimitTest(TestCase):
    def test_reserves_coverage_and_fills_remaining_slots_by_score(self) -> None:
        selected, coverage = select_provider_items(
            [("a", batch("a", 10)), ("b", batch("b", 10, 30)), ("c", batch("c", 10))],
            [],
            {},
            NOW,
            10,
        )

        self.assertEqual(Counter(row.item.title for row in selected), {"a": 1, "b": 8, "c": 1})
        self.assertEqual(coverage, (3, 3))

    def test_shared_item_covers_two_targets_under_a_single_slot(self) -> None:
        shared = batch("shared", 1)
        selected, coverage = select_provider_items(
            [("a", shared), ("b", shared + batch("other", 1, 1)), ("empty", [])],
            [],
            {},
            NOW,
            1,
        )

        self.assertEqual([row.item for row in selected], shared)
        self.assertEqual(coverage, (2, 2))

    def test_limit_stays_strict_when_coverage_is_impossible(self) -> None:
        selected, coverage = select_provider_items(
            [(name, batch(name, 2, index)) for index, name in enumerate("abcde")],
            [],
            {},
            NOW,
            3,
        )

        self.assertEqual([row.item.title for row in selected], ["e", "d", "c"])
        self.assertEqual(coverage, (3, 5))

    def test_returns_no_items_when_all_targets_are_empty(self) -> None:
        self.assertEqual(select_provider_items([("empty", [])], [], {}, NOW, 10), ([], (0, 0)))

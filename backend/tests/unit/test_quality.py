from unittest import TestCase

from backend.model.history import SeenInfo
from backend.pipeline.quality import hype_score, percentiles, repeat_penalty, term_matches

PATTERNS = [r"\bjust (dropped|released)\b", r"\binsane\b", r"!{2,}"]


class QualityTest(TestCase):
    def test_terms_match_whole_words_and_phrases_only(self) -> None:
        self.assertEqual(
            term_matches("LLM agents and KV-cache tricks", ["llm", "kv cache", "agent"]),
            {"llm", "kv cache"},
        )
        self.assertEqual(term_matches("Interference and aicache", ["inference", "cache"]), set())

    def test_one_hype_pattern_is_a_nudge_and_two_are_a_headline(self) -> None:
        self.assertEqual(hype_score("A calm guide to evals", PATTERNS), 0)
        self.assertAlmostEqual(hype_score("Claude just dropped a thing", PATTERNS), 0.35)
        self.assertAlmostEqual(hype_score("Claude just dropped!!", PATTERNS), 0.7)
        self.assertEqual(hype_score("INSANE: it just released!!", PATTERNS), 1.0)

    def test_percentiles_rank_within_the_group_and_share_ties(self) -> None:
        self.assertEqual(percentiles({"a": 10, "b": 20, "c": 30}), {"a": 0.0, "b": 0.5, "c": 1.0})
        self.assertEqual(percentiles({"a": 5, "b": 5, "c": 5}), {"a": 0.5, "b": 0.5, "c": 0.5})
        self.assertEqual(percentiles({"only": 99}), {"only": 0.5})
        self.assertEqual(percentiles({}), {})

    def test_repeats_fade_and_consumed_items_do_not_return(self) -> None:
        self.assertEqual(repeat_penalty(None, 3), 0.0)
        self.assertAlmostEqual(repeat_penalty(SeenInfo(shown=1), 3) or 0, 1 / 3)
        self.assertIsNone(repeat_penalty(SeenInfo(shown=3), 3))
        self.assertIsNone(repeat_penalty(SeenInfo(shown=1, consumed=True), 3))

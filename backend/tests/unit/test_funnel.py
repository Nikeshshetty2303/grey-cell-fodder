import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from pydantic import HttpUrl

from backend.config.domains import Lane, LaneWeights, QualityConfig
from backend.model.content import ContentItem
from backend.model.history import SeenInfo
from backend.pipeline.lanes import RankingContext, allocate, explain_run, snapshot
from backend.pipeline.ranking import Candidate
from backend.storage.candidate_pools import KEEP, pool_dir, save_pool
from backend.storage.run_history import list_runs, save_run

NOW = datetime(2026, 12, 11, tzinfo=UTC)


def candidate(external_id: str, title: str, followed: str | None = None) -> Candidate:
    item = ContentItem(
        provider="hacker_news",
        external_id=external_id,
        content_type="post",
        title=title,
        url=HttpUrl(f"https://example.com/{external_id}"),
        published_at=NOW - timedelta(hours=2),
    )
    return Candidate(item, {("id", external_id)}, targets={followed} if followed else set())


def lane(lane_id: str, slots: int, min_slots: int = 2) -> Lane:
    weights = LaneWeights(relevance=1.0, freshness=0.5, trust=0.5)
    return Lane.model_validate(
        {"id": lane_id, "name": lane_id, "slots": slots, "min_slots": min_slots, "weights": weights}
    )


def context(
    lanes: list[Lane],
    quality: QualityConfig | None = None,
    history: dict[tuple[str, str], SeenInfo] | None = None,
) -> RankingContext:
    return RankingContext.build(lanes, quality or QualityConfig(), {}, history or {}, {}, 10)


class FunnelTest(TestCase):
    def test_every_candidate_is_counted_where_it_ended_up(self) -> None:
        ctx = context(
            [lane("latest", 2)],
            QualityConfig(anchors=["agents"]),
            history={("hacker_news", "seen"): SeenInfo(shown=1, consumed=True)},
        )
        candidates = [
            candidate("a", "Agents one"),
            candidate("b", "Agents two"),
            candidate("c", "Agents three"),
            candidate("off", "A chess engine"),
            candidate("seen", "Agents again"),
        ]
        selected = allocate(candidates, ctx, NOW)

        funnel = explain_run(candidates, ctx, NOW, selected)

        self.assertEqual(funnel["found"], {"hacker_news": 5})
        self.assertEqual(funnel["dropped"], {"off-topic": 1, "already seen or used": 1})
        self.assertEqual((funnel["passed"], funnel["shown"]), (3, 2))
        self.assertEqual(funnel["cut"], {"lane full": 1})

    def test_a_cut_says_whether_the_item_was_below_the_bar_or_out_of_room(self) -> None:
        ctx = context([lane("latest", 1, min_slots=0)])
        ctx.judging = True
        candidates = [candidate("f", "Followed", followed="t"), candidate("d", "Found")]
        selected = allocate(candidates, ctx, NOW)

        funnel = explain_run(candidates, ctx, NOW, selected)

        self.assertEqual(funnel["cut"], {"below the bar": 1})

    def test_the_snapshot_holds_what_the_lane_stage_needs_and_is_plain_json(self) -> None:
        ctx = context([lane("latest", 2)])
        candidates = [candidate("a", "Story", followed="t1")]
        allocate(candidates, ctx, NOW)

        pool = json.loads(json.dumps(snapshot(candidates, ctx, NOW)))

        self.assertEqual(pool["lanes"][0]["id"], "latest")
        row = pool["candidates"][0]
        self.assertEqual((row["targets"], row["judgment"]), (["t1"], None))
        # The allocation copies a lane onto the item. The snapshot keeps the raw candidate.
        self.assertNotIn("lane", row["item"])


class StorageTest(TestCase):
    def test_runs_keep_their_funnel_and_pools_keep_only_the_latest(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict(os.environ, {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            item = candidate("a", "Story").item
            save_run("ai-engineering", False, {}, [item], funnel={"shown": 1})
            self.assertEqual(list_runs("ai-engineering")[0].funnel, {"shown": 1})

            for index in range(KEEP + 2):
                path = save_pool("ai-engineering", f"run-{index}", {"n": index})
                os.utime(path, (index, index))
            kept = sorted(file.stem for file in pool_dir("ai-engineering").glob("*.json"))
            self.assertEqual(len(kept), KEEP)
            self.assertNotIn("run-0", kept)

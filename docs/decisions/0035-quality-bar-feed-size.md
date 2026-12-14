# 0035 — Let quality set the feed's size

**Accepted 13 Dec 2026, built in stages.** Would amend [ADR 0021](0021-lanes-and-quality-gates.md) and
[ADR 0033](0033-recommendation-gates.md).

## Problem

Three fixed limits decide the feed, and they were not designed together:

- Lane slots (6, 6, 4, 6) fix every run at about 22 items, on a strong day or a weak one.
- A per-source "Items per run" cap cuts a source's next item even when it outscores
  everything left. The same number also sets how much is fetched, so lowering it to see
  less of a source also gives the ranker less to choose from.
- A hidden per-target cap per lane.

What we know today (13 Dec): runs store no candidate pool or per-stage counts, so where
candidates are lost cannot be measured. The judge reads at most 60 items a run (6 requests
of 10). Of the 151 items it has judged, 71 have fit 3 or more and 45 have fit 4 or more. All
22 shown in the latest run were judged, with fit 3 to 5. The judge budget, not the limits,
may be what bounds the feed.

## Decision

1. **Measure first.** Each run records a funnel: candidates per source, items removed by
   each gate, items judged, items clearing the bar, and items cut by the size ceiling.
2. **Fetch apart from display.** Each target is read up to a fixed amount (25), whatever
   the reader's preferences.
3. **A quality bar decides inclusion.** A judged discovery needs fit 3 or more (unchanged).
   A judged item from a followed source needs fit 2 or more. An unjudged item, when the
   judge is off or out of budget, needs a heuristic score above its lane's threshold.
4. **Lanes flex.** Each lane has a minimum and a maximum instead of fixed slots. A lane
   takes every item over the bar up to its maximum, and tops up to its minimum from below
   the bar only with items that passed the gates.
5. **One feed-size ceiling.** The reader picks about 20, 40 or 60. Lane maximums scale
   with it, and so does the number of items sent to the judge.
6. **Soft diversity.** Hard per-source and per-target caps are replaced by a penalty that
   grows with each further item from the same source and target.
7. **Per-source weight.** "Items per run" becomes More, Normal or Less, a score adjustment.
   Stored limits map to it once: 5 or fewer is Less, 15 or more is More, otherwise Normal.
8. **Ranker version `lanes-v5`**, judged against a fixed candidate set recorded from a
   real run, with NDCG@10 and precision@10 against existing ratings next to `lanes-v4`.

## Approvals and progress

Approved on 13 Dec: the schema change, a larger judge budget for a 40 or 60 item feed, and
turning the per-source limit into a weight. The reader chose to measure before building.

- **Built (stage 1):** schema 9 adds `feed_runs.funnel`, filled by `explain_run` in
  `pipeline/lanes.py` and shown on each run in Activity. Each run's candidate pool,
  judgments, history and preferences are written by `snapshot` to
  `backend/data/candidate-pools/<domain>/<run>.json`, keeping the latest 30. Runs from
  before schema 9 have no funnel.
- **Built (stage 2, ranker `lanes-v5`), from the 13 Dec run's funnel:** 227 found, 129
  removed before ranking, 47 never reached a lane (all unread by the judge, mostly recent
  papers and Hacker News posts without topic words), 30 cut for space with 20 rated 3 or more.
  - Targets are read up to 20 recent items each (`TARGET_FETCH`), apart from display.
  - The bar is fit 3, or 2 for followed sources (`QualityConfig.bar_fit`,
    `bar_fit_followed`). Unjudged followed items clear it. Unjudged discoveries clear it only
    when the judge is unavailable for the run, so the heuristics decide as before.
  - `Lane.slots` is the maximum at about 20 items and multiplies by feed size / 20.
    `Lane.min_slots` (default 2) is topped up from below the bar. `followed_share` and the
    per-source caps are gone. Each pick from a provider lowers its next item by 0.15.
    `max_per_target` stays and also multiplies with the feed size.
  - Feed size (20, 40 or 60, default 40) is saved with the source settings. Each source has
    a weight, More (+0.3), Normal or Less (-0.3). Saved limits convert once: 5 or fewer is
    Less, 15 or more is More.
  - The shortlist lets unjudged items in without keyword relevance, so the judge reads
    them. The judge budget is now 12 requests a run and 60 a day.
  - Replayed on the saved pool, `lanes-v5` shows 21, 34 and 41 items at sizes 20, 40 and
    60, all rated 3 or more except two unread at 60. `lanes-v4` showed 21.
- **Not yet done:** NDCG@10 and precision@10 against ratings. Ratings were reset on 13 Dec,
  so there are too few labels to score.

## Consequences

Strong days show more and weak days less. Settings get simpler. Without judging, size rests
on heuristic thresholds that need calibrating on the recorded candidate set.

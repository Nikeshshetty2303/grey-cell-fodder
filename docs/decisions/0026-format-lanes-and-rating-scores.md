# 0026 — Format-only lanes, scores learned from ratings, repeats counted by day

**Status:** accepted
**Date:** 12 Dec 2026
**Amends:** ADR 0021

## Context

Each lane filtered on both provider and content type, so a good item could be shut out of a lane
because of where it came from. Ratings hid the item and fed the persona, but changed no scores,
and the persona only affects items judged afterwards. An unopened item disappeared after three
runs, even when all three were on the same day.

## Decision

- **Lanes are defined by format.** The AI Engineering lanes drop their provider lists and keep
  content types. Learn also accepts Hacker News posts. `Lane.providers` stays available for a
  domain that needs it.
- **Releases and news go to What's new.** A lane can list `exclude_formats`, the judge's formats
  that belong elsewhere. Learn and Articles exclude `release` and `news`. The scarcest lane fills
  first, so before this a small Articles lane took a model launch (GPT-6.3 Astra) away from What's
  new. Unjudged items are not affected.
- **Ratings, saves, and opens change scores.** Each source and topic gets an affinity between -1
  and 1, worked out from the stored history on every run, with a prior of three neutral
  observations. It adds up to 0.5 (source) and 0.3 (topic) to a score.

  | Reaction | Source | Topics | Depth |
  |---|---|---|---|
  | Useful, saved | up | up | |
  | Opened | up a quarter as much | up a quarter as much | |
  | Skip: clickbait, slop, or no reason | down | | |
  | Skip: off-topic | down | down | |
  | Skip: too basic | | | penalise intro more |
  | Skip: too advanced | | | penalise intro less, advanced more |
  | Skip: seen it | | | |

  A source is a YouTube channel, a GitHub repository, or a web host. Paper hosts have none.
  An item counts once: its latest rating, else a current save, else an open.
- **Repeats count days, not runs.** `max_repeat_views` is now days (UTC) shown.
- The ranker version is `lanes-v2`.

No schema change. Archived items gain a `channel` field.

## Consequences

- Videos archived before this change have no channel, so their ratings count towards topics only.
- Opens are far more common than ratings, so they carry much of the signal. A source that is
  often shown and never opened is not penalised.
- Affinity reorders items. It does not override the gates or the judge's drop rules.
- The weights are guesses until an offline replay can score them against ratings.

# 0028 — Stricter gates for new uploads and weak judge scores

**Status:** accepted
**Date:** 12 Dec 2026
**Amends:** ADRs 0021 and 0023

## Context

Discovered YouTube videos with 1 to 98 views reached What's new. All were uploaded the same day,
and uploads under a day old skipped the view minimum. One came from a channel with three
subscribers. Separately, the judge dropped a discovered item only at fit 1 or below, so items it
rated fit 2, often intro level, still filled slots. The items with fit 4 or 5 were the ones the
reader wanted.

## Decision

Three new `quality` settings, all for discoveries only. Items from followed sources keep the old
rules and only rank lower.

- `new_video_min_subscribers` (AI Engineering: 100,000). A video under a day old skips
  `min_video_views` only when its channel has at least this many subscribers. A hidden count
  does not qualify. 0 keeps the old behaviour.
- `min_discovery_fit` (AI Engineering: 3; default 2, the old rule). Discoveries the judge rates
  below it are dropped.
- `drop_thin_intro` (AI Engineering: on). Discoveries the judge calls intro level with
  substance 2 or less are dropped.

Curated pools (lab blogs, GitHub releases) count as discoveries here, as for the other gates.

## Consequences

- On the cached judgments, the fit rule drops about a third of judged blog posts, videos, and
  GitHub releases that previously passed. Lanes may show fewer items on a thin day.
- A good video from a small channel appears a day late, once it has 500 views.
- Unjudged items are not affected by the fit rules.

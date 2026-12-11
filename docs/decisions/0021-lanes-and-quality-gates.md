# 0021 — Intent lanes and quality gates

**Status:** accepted
**Date:** 11 Dec 2026

The feed was organized around providers and ranked by recency plus keyword matches. Hype,
off-topic posts, and repeats reached the top because nothing measured quality or remembered
what the reader had already seen. This decision replaces that with intent lanes and gates.
It adds no LLM call, embedding, or learned weight.

## Lanes

A domain profile (`backend/config/domains.json`) defines its own lanes. A lane is one reading
intent: a name, slot count, allowed providers and content types, a freshness half-life and
maximum age, the share of slots for followed sources, cue words, and weights for these
features, each scaled 0 to 1: relevance, freshness, trust, engagement, cue, noise, and
repeat. AI Engineering has four lanes: What's new, Learn, Research, and Articles. Another
domain defines different lanes, providers, and terms without code changes. A domain with no
lanes gets one generic `feed` lane.

An item can qualify for several lanes. The lane with the fewest eligible candidates fills
first, so a scarce lane is not starved. Each lane splits its slots between followed sources
and discoveries (50/50 by default), borrows from the other side when one runs short, and
limits any one followed source to two items. A provider's display limit now caps that
provider across the whole feed. Results appear in profile lane order, and each item records
its lane and the reasons it was chosen.

## Quality gates

Discoveries that fail a gate are dropped. Followed items are penalised instead.

- **Anchors and negatives.** A discovery must match an anchor term in its title or
  description. A negative term in its title blocks it.
- **Hype.** Case-insensitive patterns, 0.35 per match. A discovery at or above the domain's
  `hype_drop` (0.5) is dropped.
- **Engagement.** Hacker News queries ask Algolia for stories from the last 14 days at or above
  the domain's minimum points. Points and comments are kept. YouTube stats and duration are
  fetched for every candidate before ranking. Shorts and videos under a minute are dropped.
  Engagement is a percentile within a provider. A lane scores it by `rate` (views or points
  per day, for news) or `total` (views and like ratio, for evergreen lanes such as Learn). A
  like ratio only counts from 1,000 views.
- **Repeats and stale items.** An item opened, saved, or rated is never shown again. An unopened
  item fades after each run that showed it and disappears after three.

## Ratings

The reader can rate an item up or down in the feed. A downvote takes one reason: off-topic,
clickbait, seen it, too basic, or too advanced. Ratings are stored with the run, position,
lane, and ranker version. For now they only stop that item returning. Learning weights from
them is later work.

## Presentation

A lane run opens as a compact briefing. A sticky lane switcher (All plus each lane, with counts)
sits under a small header, and each lane has a one-line purpose from its `description` in the
profile. A row shows the title, one badge that says whether the item comes from a followed
source or from discovery, the source, age, and points, views, or length, and a short
description stripped of links, timestamps, and promotion. Actions are labeled: Useful, Skip
(which asks why), and Save. A skipped item collapses to one line with a Show link. Provider
filters and coverage notes live under "Sources & details". Runs from before lanes keep the
provider view. The badge reads the first reason, which is always how the item reached the feed.

## Storage

Schema version 5 adds `lane` and `reasons` to `feed_run_items` and a `feed_ratings` table.
Lane and reasons belong to a run, so they are not part of an item version. Item versions also
omit the live `signals` (points, comments, duration), as they already omit YouTube counts. The
ranker version is `lanes-v1`.

## Supersedes

- ADR 0017 (the 30/70 YouTube split) and the discovery display order in ADR 0018. The search
  order is now one input to a candidate's relevance. YouTube stats are fetched before ranking,
  not after, but remain display-only in the archive.
- The first-ten-slots rule in ADR 0006 and the per-provider selection in ADR 0008. Providers
  hand every candidate to the lane stage with no earlier cut, because engagement is only
  known once stats arrive. Followed sources are kept in view by the per-source cap and the
  followed share, not by a coverage pass.

## Consequences

- Relevance is still keyword based. Titles like "Covers Model evaluation" can overstate a
  match. Judging depth and true topic fit needs ratings data first, then an LLM scorer judged
  against an offline evaluation.
- Strict gates can leave a lane short. Followed authors who post rarely may fill few slots.
  Thresholds are config, not code.
- Hacker News returns few stories at 20 points. Lower `min_hn_points` for more.
- No `ranking.yaml` is used. Weights live per lane in the domain profile.

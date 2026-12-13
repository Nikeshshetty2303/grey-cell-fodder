# 0031 — Correct ranking inputs and paper history

**Accepted 13 Dec 2026.** Amends [ADR 0008](0008-shared-provider-limits.md),
[ADR 0021](0021-lanes-and-quality-gates.md), [ADR 0022](0022-curated-source-pools.md)
and [ADR 0026](0026-format-lanes-and-rating-scores.md).

New runs record `lanes-v3`. Feedback and ratings on existing runs still use the version
originally stored with each run. Lane weights, quality thresholds and the judge rubric stay
unchanged.

## Engagement and relevance

A rate lane now divides points, including article discussion points, by elapsed days since
publication. Use a one-day minimum, as for video views, so a few minutes of activity cannot
produce an inflated daily rate. A total lane still compares raw point totals. Percentiles
remain provider-specific.

Match vocabulary and candidate text using the same case folding and word splitting.
For example, `open-weight model` matches `open weight model`. A phrase must match whole
words. Ignore terms that contain no words. This rule also applies to gates, lane cues and
topic preferences.

## Candidate pool

A saved target requests at least its configured fetch count and enough candidates for
the provider display limit, within the existing 10 to 50 bounds. With no display limit it
requests 50. Provider-specific adapter caps still apply. A display limit of one lets the
ranker consider all 40 configured Daily Papers candidates and display at most one.
Discovery query budgets stay unchanged.

## Paper identity

Use the base numeric arXiv identifier for papers from arXiv and Hugging Face Daily Papers.
Look in the external ID first, then the URL. Ignore version suffixes, PDF extensions,
query strings and fragments. Unrecognized IDs and other providers retain their original
provider and ID pair.

Use this identity for same-run deduplication, repeat checks and comparison with the
preceding run for new-item badges. Count the union of UTC dates shown in each domain.
An open, save or rating on any copy suppresses all copies in that domain. Where both
copies pass the gates, keep the Hugging Face version with its engagement data.

Original IDs, run contents, feedback records and judgment cache keys remain intact.
The history reader derives the identity at read time, including for older runs.
No migration is required.

# 0032 — Separate recommendation memory from the archive

**Accepted 13 Dec 2026.** Amends [ADR 0031](0031-ranking-inputs.md).

Clearing runs should leave repeat penalties and personalization intact. Schema 8 copies
distinct UTC exposure days from existing runs and writes new exposures in the same
transaction as each run. It keeps the domain, provider, external ID and day, plus a URL
for papers so the shared paper key still works after archive cleanup. Previously deleted
runs cannot supply missing exposure dates.

Settings → Storage offers a separate reset with confirmation. In one transaction,
delete that domain's exposure days and set its UTC cutoff for feedback, ratings and
bookmarks. Recommendation queries and the generated persona activity use only events
after that cutoff. The next persona read or run refreshes the generated file.
Existing runs never repopulate exposures after reset. New runs count from day one,
even if the reset occurred earlier the same day.

The reset preserves archived runs, browser read marks, saved items, ratings, source
settings, topics, stated preferences and the shared item judgment cache. Previous
ratings can still appear on cards. New badges still compare adjacent archived runs.
Both destructive actions use the run lock to avoid racing an active refresh.

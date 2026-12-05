# 0012 — Persist completed feed runs in SQLite

The run archive uses Python's built-in SQLite driver with WAL mode and a versioned
schema. It opens `backend/data/feed.sqlite3` by default. Set `GCF_DB_PATH` to use
a separate file for tests or a different data directory.

A run records its domain, UTC completion time, Discovery setting, target coverage,
and ordered results. The database keeps one item identity per provider and external ID.
Runs reference immutable versions of the display fields so an updated title or snippet
cannot rewrite earlier results. Unchanged versions are shared. The transaction includes
the entire run, all versions, and the comparison with the preceding run.

The web app uses `/api/feed/runs` to create, retrieve, and clear the selected
domain's archive. The existing `/api/feed/refresh` endpoint keeps its response
contract. Refreshes with zero results still report that outcome in the feed.
Older browser runs remain available in their original browser. Demo runs use
separate browser storage.

This records the rendered feed. Raw provider payloads, engagement history, feedback
events, and saved source settings have separate future milestones.

# 0001 — SQLite first, Postgres later

**Status:** accepted
**Date:** 13 Nov 2026

## Context

Single user, local, on-demand runs. Phase 0 and 1 store items, metric snapshots, runs, and
events — hundreds of rows per run, tens of thousands per year. Phase 2 adds embeddings and
clustering, which want vector search.

## Decision

Use SQLite in WAL mode as the only datastore through Phase 1. Add Postgres + pgvector in
Phase 2, when embeddings and clustering actually exist, via Alembic migrations and a thin
repository layer.

## Consequences

- Zero setup, zero hosting, one file to back up. `backend/data/feed.sqlite3` (gitignored).
  `GCF_DB_PATH` points the app at another file (ADR 0012).
- The storage layer (`backend/storage/`) must stay free of SQLite-only SQL, so the move to
  Postgres is a config change plus migrations, not a rewrite.
- No concurrent writers assumption beyond one backend process. That is deliberate: one run at
  a time, guarded by a lock.
- WAL, foreign keys, and a busy timeout must be set on every connection, not just at creation.

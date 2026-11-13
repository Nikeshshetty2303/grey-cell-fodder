# Status

**Phase:** 0 — Fetch and display (no LLM)
**Last updated:** 13 Nov 2026

## Done

- [x] Decisions locked: build order A, flat backend layout, Python 3.12 + uv, vanilla
      HTML/CSS/JS served by FastAPI, four Phase 0 sources (HF deferred)
- [x] Repo foundation: git, uv, justfile, CI, pre-commit, AGENTS.md, ADRs
- [x] Folder skeleton and a runnable FastAPI app that serves `web/`
- [x] Docs reconciled with the decisions above

## Next (in order)

1. `settings.py` + logging + SQLite engine in WAL mode; `models/domain.py` and
   `models/tables.py`; Alembic revision 0001
2. `core/http.py` (User-Agent, timeouts, retries, ETag cache) and `core/ratelimit.py`
3. Hacker News adapter + `storage/repo.py` upserts + `scripts/fetch_once.py`, with fixture tests

## Open decisions

- **Event context (recommended).** Add `events.context` JSON (`sort`, `source_filter`,
  `page_size`) plus `session_id` and `client_ts`. Without it, position-based labels are
  ambiguous and dwell time can never be computed later.
- **Metric snapshots (recommended).** Add `metrics_hash` and append only when metrics change;
  otherwise `item_metrics` grows thousands of duplicate rows and velocity gets noisy.
- **Raw payload history (recommended).** Append-only `raw_payloads` table so payload history
  survives adapter changes; `items.raw` alone keeps only the latest copy.
- **Run reproducibility (recommended).** `runs.config_hash` and `runs.ranker_version`.
- **Pinned lists.** Which Substacks and YouTube channel IDs seed `sources.yaml`.
- **GitHub repo.** Local git is initialised; `gh auth login` + `gh repo create` still to do.

## Notes

- `.env` needs only `CONTACT_EMAIL` in Phase 0.
- YouTube Phase 0 uses channel RSS: no API key, no quota. Verify `media:statistics` and
  `media:starRating` are present against a fixture on day 1; if absent, fall back to the Data
  API `videos.list` (1 quota unit per 50 ids).
- Estimated effort for Phase 0 is ~5 focused days, but 1–2 weeks part-time is realistic.

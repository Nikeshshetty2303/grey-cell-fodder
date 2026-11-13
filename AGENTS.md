# AGENTS.md — Grey Cell Fodder

Rules for AI agents working in this repo. Read `STATUS.md` **first**: it holds the volatile
state (current phase, next tasks, open decisions). This file holds the rules that should not
change often.

## What this is

A single-user, run-on-demand feed and learning tool for AI engineering content. Python
backend (FastAPI + SQLite), vanilla web frontend served by the same process. No LLM in Phase 0.

Read in this order:

1. `STATUS.md` — where we are, what is next
2. `docs/phase-0.md` — the current build plan
3. `docs/initial-plan.md` — full idea, architecture, roadmap
4. `docs/decisions/` — ADRs; they override older prose when they disagree

## Hard rules

- **Phase 0 has no LLM calls, no embeddings, no clustering, no learned ranking.** Do not add
  them early, even partially.
- **Keep the app runnable at every commit.** `just check` must pass before you claim done.
- **Do not add a dependency without asking.** Do not add a framework, bundler, or Node
  toolchain to `web/`.
- **Do not edit `docs/initial-plan.md` or `docs/phase-0.md` without explicit approval.**
  Record decisions in `docs/decisions/` and reflect them in `STATUS.md`.
- **Never commit secrets.** `.env` is gitignored; only `.env.example` is tracked.
- **No background schedulers, queues, or always-on crawling.** One click, one run.
- **Stop and ask** before: changing the DB schema, changing the adapter contract, adding a
  new source, or touching more than one layer (source / pipeline / storage / api / web) in a
  single task.

## Commands

| Task | Command |
|---|---|
| Install / sync | `just install` |
| Dev server | `just dev` → http://127.0.0.1:8000 |
| Tests (offline) | `just test` |
| Lint + format + types | `just lint` |
| Everything CI runs | `just check` |
| New migration | `just new-migration <name>` |

Raw equivalents: run `uv run <cmd>` from `backend/`. There is no `make` on this machine.

## Layout (flat modules — ADR 0002)

- `backend/main.py` — FastAPI wiring only (routers, static mount). No business logic.
- `backend/sources/` — one file per source. The only code that knows a source's API.
- `backend/core/` — shared plumbing: HTTP client, rate limiter, URL canonicalization.
- `backend/storage/` — engine, session, repositories (upserts, snapshots, events).
- `backend/pipeline/` — orchestration: fan out, collect `SourceResult`s, persist.
- `backend/api/` — routers: `items`, `runs` (SSE), `events`.
- `backend/models/domain.py` — Pydantic models for data in flight.
- `backend/models/tables.py` — SQLAlchemy tables for data at rest.
- `backend/config/` — `sources.yaml`, `ranking.yaml`. Config over code.
- `web/` — static files served by FastAPI: `index.html`, `styles.css`, `js/`.

## Contracts

- Adapters implement `SourceAdapter.fetch(cursor) -> FetchResult`, returning normalized
  `Item`s plus `next_cursor` and `quota_used`. Adapters must not import `storage`, `api`, or
  `pipeline`.
- Items are unique on `(source, external_id)` and upserted. Running twice is always safe.
- Engagement is append-only: never update an old metric snapshot.
- Every feedback event records the item, run, rank position shown, and ranker version shown.
- One broken source never fails a run. Each source reports status, counts, error, and duration.
- Raw payloads are kept so ranking changes can be replayed offline without refetching.

## Conventions

- Python 3.12 only (ADR 0002). Type hints on all public functions. Ruff for lint and format,
  mypy for types. Line length 100.
- Store timestamps as UTC, timezone-aware. Never use a naive `datetime.now()`.
- `snake_case` for Python; lowercase source keys (`hackernews`, `arxiv`, `rss`, `youtube`).
- Tests never touch the network. Adapter `normalize()` is tested against recorded fixtures in
  `backend/tests/fixtures/`; httpx calls are mocked with `respx`.
- Comments explain *why*, not *what*. No commented-out code, no dead branches.
- Frontend: vanilla ES modules, no build step. Keep DOM code small; one module per concern.

## Working style

- One concern per change. State which layer you touched and how you verified it.
- If a task needs more than ~3 files or a new abstraction, stop and propose a plan first.
- When you finish a task: update `STATUS.md`. If you made a structural decision, add an ADR.

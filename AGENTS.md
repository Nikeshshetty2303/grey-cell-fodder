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

- **LLM calls are allowed for judging content (ADR 0023), within these limits:** free models
  only (OpenRouter `:free` or `openrouter/free`; the gateway refuses others), batched requests,
  a daily request budget, every judgment cached, and the heuristics as the fallback when the
  LLM is unavailable. Send only public content and the persona. No embeddings, clustering, or
  learned ranking yet.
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
| New migration | not defined yet; the app uses a versioned SQLite schema, not Alembic (see `docs/phase-0.md` §0) |

Raw equivalents run from the repository root, for example
`uv run --no-project --python 3.12 --with-requirements requirements-dev.txt ruff check backend`.
There is no `make` on this machine.

## Layout (flat modules — ADR 0002, amended by ADR 0010)

- `backend/main.py` — FastAPI wiring only (routers, static mount). No business logic.
- `backend/api/` — routers. Currently `feed.py`, which serves everything under `/api/feed/`.
- `backend/sources/` — one file per source (`hacker_news.py`, `arxiv.py`, `substack.py`,
  `youtube.py`, `hf_papers.py`, `blogs.py`, `github.py`, `tavily.py`), plus the shared
  `_feed_parser.py`. The only code that knows a source's API.
- `backend/pipeline/` — orchestration: `refresh.py` (fetch, evidence, judging), `ranking.py`
  (merge and dedupe), `quality.py` (gates and scoring helpers), `lanes.py` (shortlist and lane
  allocation), `judge.py` (LLM rubric and batching), `youtube_discovery.py` (topic queries).
- `backend/llm/` — `gateway.py`: free OpenRouter models only, fallback, request budget.
- `backend/storage/` — SQLite: `db.py` (connection and versioned schema), `run_history.py`,
  `feedback.py`, `ratings.py`, `seen.py` (what was shown or acted on), `judgments.py` (judgment
  cache and LLM call log), `persona.py` (persona file), `source_preferences.py`.
- `backend/model/` — Pydantic models: `content.py`, `sources.py`, `youtube_discovery.py`.
  `backend/models/` is an empty placeholder.
- `backend/config/` — `sources.json` (provider and target defaults), `domains.json` (domain
  profiles: lanes, quality gates, topics), `ranking.yaml` (unused
  placeholder; weights live per lane), and `domains.py` (loader).
- `backend/core/` — placeholder with a docstring only. Shared HTTP, rate-limit, and URL helpers
  are not built yet.
- `backend/tests/unit/` — `unittest` suite.
- `web/` — static files served by FastAPI: `index.html`, `styles.css`, `js/`.

## Contracts

_The current code differs from the contracts below. Adapters are async functions
(`fetch_<source>(target, client) -> list[ContentItem]`), with no cursors, `FetchResult`, metric
snapshots, or raw payload tables yet. Changing the code or these rules needs approval first
(see Hard rules)._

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
- `snake_case` for Python. Lowercase source keys: `hacker_news`, `arxiv`, `substack`, `youtube`
  (ADR 0020).
- Tests never touch the network. Tests that run the pipeline must switch off every provider
  they do not mock, including the curated ones that ship enabled, and set `OPENROUTER_KEY` to
  an empty string so the judge stays off. Adapter output is tested against recorded fixtures in
  `backend/tests/fixtures/`. httpx calls are mocked in tests; `respx` is not a dependency yet,
  so adding it needs approval.
- Comments explain *why*, not *what*. No commented-out code, no dead branches.
- Frontend: vanilla ES modules, no build step. Keep DOM code small; one module per concern.

## Working style

- One concern per change. State which layer you touched and how you verified it.
- If a task needs more than ~3 files or a new abstraction, stop and propose a plan first.
- When you finish a task: update `STATUS.md`. If you made a structural decision, add an ADR.

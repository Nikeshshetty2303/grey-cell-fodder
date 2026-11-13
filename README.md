# Grey Cell Fodder

*Feed for the little grey cells.*

A personal, on-demand feed and learning tool for AI engineering content. It fetches from
sources I choose, ranks by what matters, and (later) helps me actually learn and retain it.

**Status:** Phase 0 — fetch and display. No LLM, no embeddings, no ranking beyond simple sorts.
See [`STATUS.md`](STATUS.md) for the live state and [`docs/initial-plan.md`](docs/initial-plan.md)
for the full idea.

## Quickstart

Prerequisites: [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just).
Python 3.12 is managed by `uv` and pinned in `backend/.python-version`.

```powershell
just install   # sync dependencies, install git hooks
just dev       # http://127.0.0.1:8000
just check     # ruff + mypy + pytest
```

Without `just`, run from `backend/`: `uv run uvicorn main:app --reload` and `uv run pytest`.

## Layout

```
backend/          FastAPI app, adapters, storage, pipeline (flat modules, see ADR 0002)
  sources/        one file per source; the only code that knows a source's API
  core/           shared plumbing: http client, rate limiting, URL canonicalization
  storage/        SQLite engine and repositories
  pipeline/       run orchestration
  api/            routers: items, runs (SSE), events
  models/         domain.py (Pydantic) and tables.py (SQLAlchemy)
  config/         sources.yaml, ranking.yaml
web/              vanilla HTML/CSS/ES modules, served by the backend (ADR 0003)
docs/             initial-plan.md, phase-0.md, decisions/ (ADRs), sources/ (per-source notes)
```

## Docs

- [`docs/initial-plan.md`](docs/initial-plan.md) — full idea, architecture, roadmap, costs
- [`docs/phase-0.md`](docs/phase-0.md) — the current build plan
- [`docs/decisions/`](docs/decisions/) — architecture decision records
- [`docs/sources/`](docs/sources/) — endpoints, limits, and quirks per source
- [`AGENTS.md`](AGENTS.md) — rules for AI agents working in this repo

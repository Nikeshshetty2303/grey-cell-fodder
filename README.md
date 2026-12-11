# Grey Cell Fodder

*Feed for the little grey cells.*

A personal, on-demand feed and learning tool, starting with AI Engineering. It fetches
from sources you choose and ranks items using topic relevance and recency.

**Status:** Phase 0 — deterministic fetching, discovery, and display.
See [`STATUS.md`](STATUS.md) for the live state and [`docs/initial-plan.md`](docs/initial-plan.md)
for the full idea.

## Quickstart

Install [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just).
Run these commands from the repository root. The recipes use Python 3.12 through uv.

```powershell
just install   # prepare the Python check environment and install Git hooks
just dev       # http://127.0.0.1:8000
just check     # Ruff lint and formatting, mypy, and offline unit tests
```

To run the server directly from the repository root:

```powershell
uv run --no-project --python 3.12 --with-requirements requirements.txt uvicorn backend.main:app --reload
```

Add targets in **Settings → Sources & limits**. For YouTube, copy `.env.example` to
`.env` and set `YOUTUBE_API_KEY`.

Optional: set `OPENROUTER_KEY` to let a free model read and judge the likeliest items
(ADR 0023). Only free models are called, within a daily request budget. Your persona file is
written to `backend/data/persona/<domain>.md`; edit its "What I want" section.

Optional: set `TAVILY_SEARCH_ENABLED=true` and `TAVILY_API_KEY` for public Substack discovery
(ADR 0015). Set `GCF_DB_PATH` to use a SQLite file other than `backend/data/feed.sqlite3`.

**Run it on localhost only.** The API has no authentication and spends your API keys' quotas,
so keep the server bound to `127.0.0.1` (the `just dev` default) and do not expose it.

## Layout

```
backend/          FastAPI app, adapters, and refresh pipeline
  sources/        one file per source; the only code that knows a source's API
  pipeline/       run orchestration, ranking, and YouTube topic planning
  api/            /api/feed/* endpoints (refresh, runs, saved, feedback, preferences)
  storage/        SQLite schema, run history, saved items, feedback, source settings
  model/          Pydantic models
  config/         provider defaults, domain profiles, and topics
web/              vanilla HTML/CSS/ES modules, served by the backend (ADR 0003)
docs/             initial-plan.md, phase-0.md, decisions/ (ADRs), sources/ (per-source notes)
experimentation/  scratch notebooks (not part of the app)
```

## Docs

- [`docs/initial-plan.md`](docs/initial-plan.md) — full idea, architecture, roadmap, costs
- [`docs/phase-0.md`](docs/phase-0.md) — the current build plan
- [`docs/decisions/`](docs/decisions/) — architecture decision records
- [`docs/sources/`](docs/sources/) — endpoints, limits, and quirks per source
- [`AGENTS.md`](AGENTS.md) — rules for AI agents working in this repo

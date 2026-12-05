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

## Layout

```
backend/          FastAPI app, adapters, and refresh pipeline
  sources/        one file per source; the only code that knows a source's API
  pipeline/       run orchestration and ranking
  api/            feed, source, and domain endpoints
  model/          Pydantic models
  config/         provider defaults and domain discovery profiles
web/              vanilla HTML/CSS/ES modules, served by the backend (ADR 0003)
docs/             initial-plan.md, phase-0.md, decisions/ (ADRs), sources/ (per-source notes)
```

## Docs

- [`docs/initial-plan.md`](docs/initial-plan.md) — full idea, architecture, roadmap, costs
- [`docs/phase-0.md`](docs/phase-0.md) — the current build plan
- [`docs/decisions/`](docs/decisions/) — architecture decision records
- [`docs/sources/`](docs/sources/) — endpoints, limits, and quirks per source
- [`AGENTS.md`](AGENTS.md) — rules for AI agents working in this repo

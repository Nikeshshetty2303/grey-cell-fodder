# 0002 — Python 3.12, uv, flat backend layout

**Status:** accepted; tooling and layout amended by ADR 0010 (see Current state below)
**Date:** 13 Nov 2026

## Context

The machine's system Python is 3.15.2 (released October 2026, weeks old). The project needs
`torch`/`transformers` (Phase 2), `PyMuPDF` (Phase 2), and `scikit-learn`/`hdbscan` (Phase 1).
Those publish per-minor-version wheels and consistently trail new Python releases by months.

The layout choice is between a `src/` package layout and the flat module layout drawn in
`docs/phase-0.md`.

## Decision

1. **Python 3.12**, pinned by `backend/.python-version` and `requires-python = ">=3.12,<3.13"`.
   `uv` downloads and manages the interpreter, so the system Python is irrelevant and nothing
   is installed globally.
2. **`uv`** for dependency resolution, locking (`uv.lock` committed), and running commands.
3. **Flat module layout**, as in `docs/phase-0.md`: `backend/main.py`, `backend/sources/`,
   `backend/core/`, `backend/storage/`, `backend/pipeline/`, `backend/api/`, `backend/models/`.
   One uv project rooted at `backend/` with `package = false`; the venv lives at
   `backend/.venv`.

## Why not 3.15

- It is weeks old; `cp315` wheels for the ML stack do not exist yet and will not for months.
- Failures would appear as "no matching distribution" during Phase 2 setup, not now — which
  means the cost lands at the worst moment, in the middle of the LLM work.
- Pinning costs nothing: `uv python install 3.12` is project-local and side-by-side.
- Revisit only when `torch` and `transformers` ship 3.15 wheels.

## Consequences

- `backend/` is importable as the working directory, so modules are imported as `sources.arxiv`,
  `core.http`, etc. `pytest` needs `pythonpath = ["."]` in `pyproject.toml`; without it,
  test modules under `tests/` cannot import the app modules.
- Running the app requires `cwd = backend/` (or `uv run --directory backend ...`, which `just`
  does for you).
- Flat names are fine while the app is one deployable unit. If it ever needs a second
  entrypoint or a shared library, promote to `src/greycell/` then — the imports are the only
  thing that changes.
- The root `.venv` (made with 3.15) is removed; there is exactly one environment.

## Current state (11 Dec 2026)

The code no longer matches parts of the Decision above. ADR 0010 governs where they differ.

- Python 3.12 is selected by `--python 3.12` in the `justfile` and in CI. There is no
  `backend/.python-version`, no `uv.lock`, and no `requires-python` in `pyproject.toml`.
- `pyproject.toml` (Ruff and mypy settings) is at the repository root. Dependencies are in
  `requirements.txt` and `requirements-dev.txt`. The app is not a uv project under `backend/`.
- The app runs from the repository root as `backend.main:app` (ADR 0010), so the
  `cwd = backend/` rule above no longer applies.
- Tests use `unittest` (`just test`), not pytest, so no `pythonpath` setting is needed.
- Domain models are in `backend/model/` (singular). `backend/models/` is an empty placeholder.
  `backend/core/` holds only a docstring; the planned HTTP, rate-limit, and URL modules were
  not built as shared code.

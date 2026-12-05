# 0010 — Root runtime and checks

**Status:** accepted
**Date:** 5 Dec 2026

The prototype runs as `backend.main:app` from the repository root. Keep Python 3.12
and uv. Use `requirements.txt` for runtime packages and `requirements-dev.txt` for the
existing lint, typing, and hook tools. This updates the project setup and import entry point
described in ADR 0002.

`just check` runs Ruff lint and format checks, mypy, and the standard-library unit
suite. CI runs the same checks against Python 3.12. Unit tests use local fixtures or
in-process app requests and do not fetch external feeds.

`just install` installs the Git hook from the ignored `.venv-check` environment so
Git can run it independently of the application environment.

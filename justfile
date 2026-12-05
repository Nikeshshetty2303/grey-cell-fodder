set windows-shell := ["powershell", "-NoProfile", "-Command"]

runtime := "uv run --no-project --python 3.12 --with-requirements requirements.txt"
tools := "uv run --no-project --python 3.12 --with-requirements requirements-dev.txt"
hook_python := if os() == "windows" { ".venv-check/Scripts/python.exe" } else { ".venv-check/bin/python" }

default:
    @just --list

install:
    uv venv --python 3.12 --allow-existing .venv-check
    uv pip install --python {{hook_python}} -r requirements-dev.txt
    {{hook_python}} -m pre_commit install

dev:
    {{runtime}} uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

test:
    {{tools}} python -m unittest discover -s backend/tests/unit -v

lint:
    {{tools}} ruff check backend
    {{tools}} ruff format --check backend
    {{tools}} mypy backend

fmt:
    {{tools}} ruff format backend
    {{tools}} ruff check --fix backend

check: lint test

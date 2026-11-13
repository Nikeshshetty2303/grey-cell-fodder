set shell := ["powershell", "-NoProfile", "-Command"]

# List available recipes
default:
    @just --list

# Sync dependencies and install the git hooks
install:
    uv sync --directory backend
    uv run --directory backend pre-commit install

# Run the API and serve web/ at http://127.0.0.1:8000
dev:
    uv run --directory backend uvicorn main:app --reload --port 8000

# Run the test suite (offline; never touches the network)
test:
    uv run --directory backend pytest

# Lint, format check, and type check
lint:
    uv run --directory backend ruff check .
    uv run --directory backend ruff format --check .
    uv run --directory backend mypy .

# Auto-fix formatting and safe lint issues
fmt:
    uv run --directory backend ruff format .
    uv run --directory backend ruff check --fix .

# Everything CI runs
check: lint test

# Create a new Alembic migration
new-migration name:
    uv run --directory backend alembic revision --autogenerate -m "{{name}}"

# Apply migrations
db-upgrade:
    uv run --directory backend alembic upgrade head

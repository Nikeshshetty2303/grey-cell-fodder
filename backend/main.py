"""Grey Cell Fodder API.

Wiring only: routers and static serving. Business logic belongs in `pipeline/`, `storage/`,
and `sources/` (see AGENTS.md).
"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Grey Cell Fodder", version="0.1.0")


@app.get("/api/health")
def health() -> dict[str, str]:
    """Liveness probe used by the web page and the smoke test."""
    return {"status": "ok", "phase": "0"}


# Serve the vanilla frontend from the same origin (ADR 0003).
# Mounted last so /api routes win.
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

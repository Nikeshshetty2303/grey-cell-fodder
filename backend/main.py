"""Grey Cell Fodder API."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .api.feed import router as feed_router
from .api.usage import router as usage_router

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Grey Cell Fodder", version="0.1.0")


@app.get("/health")
@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "phase": "0"}


app.include_router(feed_router, prefix="/api/feed")
app.include_router(usage_router, prefix="/api/usage")

# Mount last so API routes are matched first.
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")

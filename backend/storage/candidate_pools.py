"""Each run's full candidate pool, kept on disk so ranker changes can be replayed offline."""

import json
import os
from pathlib import Path

from .db import DEFAULT_DB_PATH

KEEP = 30  # pools per domain; older ones are deleted


def pool_dir(domain: str) -> Path:
    root = Path(os.environ.get("GCF_DB_PATH") or DEFAULT_DB_PATH).parent
    return root / "candidate-pools" / domain


def save_pool(domain: str, run_id: str, pool: dict[str, object]) -> Path:
    folder = pool_dir(domain)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{run_id}.json"
    path.write_text(json.dumps(pool), encoding="utf-8")
    for old in sorted(folder.glob("*.json"), key=lambda file: file.stat().st_mtime)[:-KEEP]:
        old.unlink(missing_ok=True)
    return path

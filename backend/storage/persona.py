import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..config.domains import Topic
from .db import DEFAULT_DB_PATH, database

STATED = "## What I want"
TOPICS = "## Topics I follow"
LEARNED = "## What my activity shows"
NOTE = (
    '<!-- Edit "What I want" freely. "Topics I follow" comes from Settings → Topics and\n'
    '"What my activity shows" from your ratings. Both are rewritten on every run. -->'
)
REASONS = {
    "off_topic": "off-topic",
    "clickbait": "clickbait or hype",
    "seen_it": "seen it",
    "too_basic": "too basic",
    "too_advanced": "too advanced",
}
NAMES = {"youtube": "YouTube", "hacker_news": "Hacker News", "hf_papers": "HF Papers"}
RECENT = 12


def persona_path(domain: str) -> Path:
    # Beside the database, so tests with a temporary database get a temporary persona.
    root = Path(os.environ.get("GCF_DB_PATH") or DEFAULT_DB_PATH).parent
    return root / "persona" / f"{domain}.md"


def _stated(text: str) -> str:
    if STATED not in text:
        return ""
    after = text.split(STATED, 1)[1]
    for marker in (TOPICS, LEARNED):
        after = after.split(marker, 1)[0]
    return after.strip()


def _label(content: str) -> str:
    item = json.loads(content)
    provider = NAMES.get(item["provider"], item["provider"].title())
    return f"({provider}) {item['title']}"


def _activity(domain: str) -> str:
    """A plain summary of what the reader did. No LLM: it is rebuilt cheaply on every run."""
    with database() as db:
        ratings = db.execute(
            """SELECT r.verdict, r.reason, v.content FROM feed_ratings r
               JOIN feed_item_versions v ON v.id = r.version_id
               WHERE r.domain = ? ORDER BY r.at DESC""",
            (domain,),
        ).fetchall()
        opens = db.execute(
            """SELECT v.content FROM feed_feedback f
               JOIN feed_item_versions v ON v.id = f.version_id
               WHERE f.domain = ? AND f.action = 'open' ORDER BY f.at DESC""",
            (domain,),
        ).fetchall()
        saved = db.execute(
            """SELECT v.content FROM feed_saved_items s
               JOIN feed_item_versions v ON v.id = s.version_id
               WHERE s.domain = ? ORDER BY s.saved_at DESC""",
            (domain,),
        ).fetchall()

    useful = [_label(row["content"]) for row in ratings if row["verdict"] == "up"]
    skipped = [
        f"{REASONS.get(row['reason'], 'no reason given')}: {_label(row['content'])}"
        for row in ratings
        if row["verdict"] == "down"
    ]
    opened = list(dict.fromkeys(_label(row["content"]) for row in opens))
    by_source = Counter(json.loads(row["content"])["provider"] for row in opens)
    reasons = Counter(
        REASONS.get(row["reason"], "no reason") for row in ratings if row["verdict"] == "down"
    )

    if not (ratings or opens or saved):
        return "Not enough activity yet. Rate items with Useful or Skip to fill this in."
    parts = [
        f"Updated {datetime.now(UTC):%Y-%m-%d}. From {len(opens)} opens, {len(ratings)} ratings, "
        f"and {len(saved)} saved items."
    ]

    def section(title: str, lines: list[str]) -> None:
        if lines:
            parts.append(f"{title}\n" + "\n".join(f"- {line}" for line in lines[:RECENT]))

    section("Found useful:", useful)
    section("Saved:", [_label(row["content"]) for row in saved])
    section("Skipped, with the reason:", skipped)
    if reasons:
        parts.append(
            "Skip reasons so far: " + ", ".join(f"{name} {n}" for name, n in reasons.most_common())
        )
    section("Opened recently:", opened)
    if by_source:
        parts.append(
            "Opens by source: "
            + ", ".join(f"{NAMES.get(p, p.title())} {n}" for p, n in by_source.most_common())
        )
    return "\n\n".join(parts)


def topics_text(topics: list[Topic]) -> str:
    """The reader's topics as plain lines, so the judge sees them without a second copy to edit."""
    lines = []
    for topic in topics:
        if not topic.enabled:
            continue
        line = f"- {topic.name}"
        if topic.description:
            line += f": {topic.description}"
        if topic.terms:
            line += f" (also: {', '.join(topic.terms[:6])})"
        lines.append(line)
    return "\n".join(lines) or "No topics yet. Add some in Settings → Topics."


def refresh_persona(
    domain: str, name: str, seed: str, stated: str | None = None, topics: str = ""
) -> str:
    """Rewrite the activity section and return the whole persona.

    The reader's own text is kept. Passing `stated` replaces it, and an empty string restores
    the profile's default.
    """
    path = persona_path(domain)
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    chosen = stated.strip() if stated is not None else _stated(existing)
    stated = chosen or seed.strip() or "Nothing stated yet."
    followed = f"{TOPICS}\n\n{topics}\n\n" if topics else ""
    text = (
        f"# Persona: {name}\n\n{NOTE}\n\n{STATED}\n\n{stated}\n\n{followed}"
        f"{LEARNED}\n\n{_activity(domain)}\n"
    )
    if text != existing:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return text


def read_persona(domain: str, name: str, seed: str, topics: str = "") -> tuple[str, str, datetime]:
    """The stated preferences, the activity summary, and when the file last changed."""
    text = refresh_persona(domain, name, seed, topics=topics)
    activity = text.split(LEARNED, 1)[1].strip() if LEARNED in text else ""
    changed = datetime.fromtimestamp(persona_path(domain).stat().st_mtime, UTC)
    return _stated(text), activity, changed

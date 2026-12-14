import json
import os
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from ..config.domains import Topic
from ..model.content import ContentItem
from ..model.judgment import PERSONA_CHARS
from .db import DEFAULT_DB_PATH, database
from .seen import reaction_history

STATED = "## What I want"
TOPICS = "## Topics I follow"
LEARNED = "## What my activity shows"
SECTION_MARKERS = (STATED, TOPICS, LEARNED)
MAX_STATED_CHARS = 2000
_PERSONA_LOCK = Lock()
ACTIVITY_RESERVE = 300
NOTE = (
    '<!-- Edit "What I want" freely. "Topics I follow" comes from Settings → Topics and\n'
    '"What my activity shows" from your ratings. Both are rewritten on every run. -->'
)
# Skip reasons as the reader sees them. A skip without a reason is stored as "down".
SKIPS = {
    "down": "no reason given",
    "off_topic": "off-topic",
    "clickbait": "clickbait or hype",
    "slop": "slop",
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


def _label(item: ContentItem) -> str:
    provider = NAMES.get(item.provider, item.provider.title())
    return f"({provider}) {item.title}"


def _activity(domain: str, patterns: str, room: int) -> str:
    """A plain summary of what the reader did, kept within `room` characters.

    No LLM: it is rebuilt cheaply on every run. Each item appears once, under the reaction
    that counts most for it, so the judge does not read the same title three times.
    """
    reactions = reaction_history(domain)[::-1]  # newest first
    with database() as db:
        opens = db.execute(
            """SELECT v.content FROM memory_feedback f
               JOIN feed_item_versions v ON v.id = f.version_id
               WHERE f.domain = ? AND f.action = 'open'""",
            (domain,),
        ).fetchall()
        ratings = db.execute(
            "SELECT COUNT(*) FROM memory_ratings WHERE domain = ?", (domain,)
        ).fetchone()[0]
        saved = db.execute(
            "SELECT COUNT(*) FROM memory_saved_items WHERE domain = ?", (domain,)
        ).fetchone()[0]
    if not reactions:
        return "Not enough activity yet. Rate items with Useful or Skip to fill this in."

    useful = [
        _label(r.item) + (" (saved)" if r.kind == "save" else "")
        for r in reactions
        if r.kind in ("up", "save")
    ][:RECENT]
    skips = [r.kind for r in reactions if r.kind in SKIPS]
    skipped = [f"{SKIPS[r.kind]}: {_label(r.item)}" for r in reactions if r.kind in SKIPS][:RECENT]
    by_source = Counter(json.loads(row["content"])["provider"] for row in opens)

    head = [
        f"Updated {datetime.now(UTC):%Y-%m-%d}. From {len(opens)} opens, {ratings} ratings, "
        f"and {saved} saved items."
    ]
    if patterns:
        head.append(f"Patterns so far:\n{patterns}")
    tail = []
    if skips:
        counts = Counter(SKIPS[kind] for kind in skips)
        tail.append(
            "Skip reasons so far: " + ", ".join(f"{name} {n}" for name, n in counts.most_common())
        )
    if by_source:
        tail.append(
            "Opens by source: "
            + ", ".join(f"{NAMES.get(p, p.title())} {n}" for p, n in by_source.most_common())
        )

    def render() -> str:
        parts = list(head)
        for title, lines in (("Found useful:", useful), ("Skipped, with the reason:", skipped)):
            if lines:
                parts.append(f"{title}\n" + "\n".join(f"- {line}" for line in lines))
        return "\n\n".join([*parts, *tail])

    # The oldest examples go first. The patterns and counts already summarise them.
    text = render()
    while len(text) > room and (useful or skipped):
        (useful if len(useful) >= len(skipped) else skipped).pop()
        text = render()
    # Very long source names or patterns can overflow even after removing every example.
    if len(text) > room:
        text = "\n\n".join([head[0], *tail])
    return text if len(text) <= room else head[0][: max(room, 0)]


def topics_text(topics: list[Topic], room: int = PERSONA_CHARS) -> str:
    """The reader's topics as plain lines, so the judge sees them without a second copy to edit."""
    active = [topic for topic in topics if topic.enabled]
    if not active:
        return "No topics yet. Add some in Settings → Topics."
    # Reserve every name before spending space on descriptions, then related terms.
    lines = [f"- {topic.name}" for topic in active]
    remaining = room - len("\n".join(lines))
    for index, topic in enumerate(active):
        description = f": {topic.description}"
        if topic.description and len(description) <= remaining:
            lines[index] += description
            remaining -= len(description)
    for index, topic in enumerate(active):
        for count in range(min(6, len(topic.terms)), 0, -1):
            suffix = f" (also: {', '.join(topic.terms[:count])})"
            if len(suffix) <= remaining:
                lines[index] += suffix
                remaining -= len(suffix)
                break
    return "\n".join(lines)


@dataclass(frozen=True)
class Persona:
    text: str
    stated: str
    topics: str
    activity: str
    updated_at: datetime


def read_persona(
    domain: str,
    name: str,
    seed: str,
    topics: str | list[Topic] = "",
    patterns: str = "",
    *,
    stated: str | None = None,
) -> Persona:
    """Refresh generated sections and return the same snapshot for Settings and the judge.

    The reader's own text is kept. Passing `stated` replaces it, and an empty string restores
    the profile's default.
    """
    with _PERSONA_LOCK:
        path = persona_path(domain)
        existing = path.read_text(encoding="utf-8") if path.exists() else ""
        chosen = stated.strip() if stated is not None else _stated(existing)
        stated = chosen or seed.strip() or "Nothing stated yet."
        head = f"# Persona: {name}\n\n{NOTE}\n\n{STATED}\n\n{stated}\n\n"
        activity_heading = f"{LEARNED}\n\n"
        topic_heading = f"{TOPICS}\n\n"
        if isinstance(topics, list):
            # Leave space for activity counts even with twenty full-length topic names.
            fixed = len(head + topic_heading + "\n\n" + activity_heading + "\n")
            topics = topics_text(topics, PERSONA_CHARS - fixed - ACTIVITY_RESERVE)
        if topics:
            head += f"{topic_heading}{topics}\n\n"
        head += activity_heading
        activity = _activity(domain, patterns, PERSONA_CHARS - len(head) - 1)
        text = f"{head}{activity}\n"
        if text != existing:
            path.parent.mkdir(parents=True, exist_ok=True)
            # A failed write must leave the previous editable file intact.
            with TemporaryDirectory(dir=path.parent) as tmp:
                pending = Path(tmp) / path.name
                pending.write_text(text, encoding="utf-8")
                pending.replace(path)
        changed = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        return Persona(text, stated, topics, activity, changed)


def refresh_persona(
    domain: str,
    name: str,
    seed: str,
    stated: str | None = None,
    topics: str | list[Topic] = "",
    patterns: str = "",
) -> str:
    return read_persona(domain, name, seed, topics, patterns, stated=stated).text

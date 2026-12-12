import json
import os
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ..config.domains import Topic
from ..model.content import ContentItem
from ..model.judgment import PERSONA_CHARS
from .db import DEFAULT_DB_PATH, database
from .seen import reaction_history

STATED = "## What I want"
TOPICS = "## Topics I follow"
LEARNED = "## What my activity shows"
NOTE = (
    '<!-- Edit "What I want" freely. "Topics I follow" comes from Settings → Topics and\n'
    '"What my activity shows" from your ratings. Both are rewritten on every run. -->'
)
# Skip reasons as the reader sees them. A skip without a reason is stored as "down".
SKIPS = {
    "down": "no reason given",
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
            """SELECT v.content FROM feed_feedback f
               JOIN feed_item_versions v ON v.id = f.version_id
               WHERE f.domain = ? AND f.action = 'open'""",
            (domain,),
        ).fetchall()
        ratings = db.execute(
            "SELECT COUNT(*) FROM feed_ratings WHERE domain = ?", (domain,)
        ).fetchone()[0]
        saved = db.execute(
            "SELECT COUNT(*) FROM feed_saved_items WHERE domain = ?", (domain,)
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
    return text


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
    domain: str,
    name: str,
    seed: str,
    stated: str | None = None,
    topics: str = "",
    patterns: str = "",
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
    head = f"# Persona: {name}\n\n{NOTE}\n\n{STATED}\n\n{stated}\n\n{followed}{LEARNED}\n\n"
    # What the reader wrote and the topics always reach the judge. Activity gets what is left.
    text = f"{head}{_activity(domain, patterns, PERSONA_CHARS - len(head) - 1)}\n"
    if text != existing:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return text


def read_persona(
    domain: str, name: str, seed: str, topics: str = "", patterns: str = ""
) -> tuple[str, str, datetime]:
    """The stated preferences, the activity summary, and when the file last changed."""
    text = refresh_persona(domain, name, seed, topics=topics, patterns=patterns)
    activity = text.split(LEARNED, 1)[1].strip() if LEARNED in text else ""
    changed = datetime.fromtimestamp(persona_path(domain).stat().st_mtime, UTC)
    return _stated(text), activity, changed

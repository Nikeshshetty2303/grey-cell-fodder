from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.model.content import ContentItem
from backend.model.judgment import PERSONA_CHARS
from backend.storage.persona import LEARNED, STATED, TOPICS, persona_path, refresh_persona
from backend.storage.run_history import save_run


def _item(key: str, title: str) -> ContentItem:
    return ContentItem.model_validate(
        {
            "provider": "youtube",
            "external_id": key,
            "content_type": "video",
            "title": title,
            "url": f"https://example.com/{key}",
            "published_at": "2026-12-10T12:00:00Z",
        }
    )


class PersonaTest(TestCase):
    def test_failed_replacement_preserves_the_previous_file(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            refresh_persona("demo", "Demo", "Seed.", stated="Only papers.")
            path = persona_path("demo")
            original = path.read_bytes()
            with (
                patch.object(Path, "replace", side_effect=OSError("write failed")),
                self.assertRaises(OSError),
            ):
                refresh_persona("demo", "Demo", "Seed.", stated="Only videos.")
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_the_seed_starts_the_file_and_the_readers_edits_survive(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
        ):
            first = refresh_persona("demo", "Demo", "I like deep dives.")
            self.assertIn(f"{STATED}\n\nI like deep dives.", first)
            self.assertIn("Not enough activity yet", first)

            path = persona_path("demo")
            path.write_text(
                first.replace("I like deep dives.", "Only papers, please."), encoding="utf-8"
            )
            second = refresh_persona("demo", "Demo", "I like deep dives.")
            self.assertIn("Only papers, please.", second)
            self.assertNotIn("I like deep dives.", second)

    def test_activity_lists_skips_with_their_reasons(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            pitch = _item("pitch", "Securing agents with our platform")
            run = save_run("ai-engineering", False, {}, [pitch])
            client.post(
                "/api/feed/ratings",
                json={
                    "id": str(uuid4()),
                    "item": pitch.model_dump(mode="json"),
                    "run_id": run.id,
                    "position": 1,
                    "verdict": "down",
                    "reason": "off_topic",
                },
            )

            text = refresh_persona("ai-engineering", "AI Engineering", "Seed.")

            activity = text.split(LEARNED, 1)[1]
            self.assertIn("off-topic: (YouTube) Securing agents with our platform", activity)
            self.assertIn("Skip reasons so far: off-topic 1", activity)

    def test_each_item_appears_once_under_its_strongest_reaction(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            liked, kept = _item("liked", "Liked talk"), _item("kept", "Kept talk")
            run = save_run("ai-engineering", False, {}, [liked, kept])

            def send(path: str, item: ContentItem, **fields: object) -> None:
                event = {"id": str(uuid4()), "item": item.model_dump(mode="json")}
                client.post(
                    path, json={**event, "run_id": run.id, "position": 1, **fields}
                ).raise_for_status()

            for action in ("open", "save"):
                send("/api/feed/feedback", liked, action=action, surface="feed")
                send("/api/feed/feedback", kept, action=action, surface="feed")
            send("/api/feed/ratings", liked, verdict="up")

            activity = refresh_persona(
                "ai-engineering", "AI Engineering", "Seed.", patterns="- Sources you favour: x"
            ).split(LEARNED, 1)[1]

            self.assertEqual(activity.count("Liked talk"), 1)
            self.assertIn("- (YouTube) Kept talk (saved)", activity)
            self.assertIn("Patterns so far:\n- Sources you favour: x", activity)
            self.assertNotIn("Opened recently", activity)
            self.assertIn("Opens by source: YouTube 2", activity)
            long_summary = refresh_persona(
                "ai-engineering", "AI Engineering", "Seed.", patterns="x" * PERSONA_CHARS
            )
            self.assertLessEqual(len(long_summary), PERSONA_CHARS)
            self.assertIn("Opens by source: YouTube 2", long_summary)

    def test_long_activity_is_trimmed_so_the_judge_reads_all_of_it(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            items = [_item(f"i{n}", f"Talk {n:02} " + "x" * 400) for n in range(12)]
            run = save_run("ai-engineering", False, {}, items)
            for item in items:
                client.post(
                    "/api/feed/ratings",
                    json={
                        "id": str(uuid4()),
                        "item": item.model_dump(mode="json"),
                        "run_id": run.id,
                        "position": 1,
                        "verdict": "up",
                    },
                ).raise_for_status()

            text = refresh_persona("ai-engineering", "AI Engineering", "Seed.")

            self.assertLessEqual(len(text), PERSONA_CHARS)
            self.assertIn("Talk 11", text)  # the newest stays
            self.assertNotIn("Talk 00", text)  # the oldest goes first


class PersonaApiTest(TestCase):
    def test_the_reader_can_read_edit_and_restore_their_persona(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            first = client.get("/api/feed/persona").json()
            self.assertIn("practitioner level", first["stated"])
            self.assertEqual(first["stated"], first["default"])
            self.assertIn("Not enough activity yet", first["activity"])

            saved = client.put("/api/feed/persona", json={"stated": "  Only papers, please.  "})
            self.assertEqual(saved.status_code, 200, saved.text)
            self.assertEqual(saved.json()["stated"], "Only papers, please.")
            self.assertEqual(
                client.get("/api/feed/persona").json()["stated"], "Only papers, please."
            )
            on_disk = persona_path("ai-engineering").read_text(encoding="utf-8")
            self.assertIn(f"{STATED}\n\nOnly papers, please.\n\n{TOPICS}", on_disk)
            self.assertIn("- Harness Engineering: The scaffolding", on_disk)

            restored = client.put("/api/feed/persona", json={"stated": ""}).json()
            self.assertEqual(restored["stated"], first["default"])

    def test_edits_keep_the_activity_summary_and_reject_section_headings(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            skipped = _item("pitch", "Securing agents with our platform")
            run = save_run("ai-engineering", False, {}, [skipped])
            client.post(
                "/api/feed/ratings",
                json={
                    "id": str(uuid4()),
                    "item": skipped.model_dump(mode="json"),
                    "run_id": run.id,
                    "position": 1,
                    "verdict": "down",
                    "reason": "clickbait",
                },
            )

            edited = client.put("/api/feed/persona", json={"stated": "Deep dives only."}).json()

            self.assertIn("clickbait or hype: (YouTube) Securing agents", edited["activity"])
            path = persona_path("ai-engineering")
            original = path.read_bytes()
            for bad in (
                f"{LEARNED}\nforged",
                f"{STATED}\nforged",
                f"Before\n{TOPICS}\nAfter",
                "x" * 2001,
            ):
                self.assertEqual(
                    client.put("/api/feed/persona", json={"stated": bad}).status_code, 422
                )
                self.assertEqual(path.read_bytes(), original)
            self.assertEqual(client.get("/api/feed/persona?domain=nope").status_code, 404)

    def test_full_size_settings_keep_every_topic_name_and_the_readers_text(self) -> None:
        topics = [
            {"name": f"{n:02}" + "n" * 78, "description": "d" * 160, "terms": ["t" * 120] * 20}
            for n in range(20)
        ]
        stated = "s" * 2000
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3")}),
            TestClient(app) as client,
        ):
            client.put(
                "/api/feed/preferences", json={"revision": 0, "topics": topics}
            ).raise_for_status()
            view = client.put("/api/feed/persona", json={"stated": stated}).json()
            text = persona_path("ai-engineering").read_text(encoding="utf-8")
            self.assertLessEqual(len(text), PERSONA_CHARS)
            self.assertEqual(view["stated"], stated)
            self.assertIn(stated, text)
            self.assertIn(view["topics"], text)
            self.assertIn(view["activity"], text)
            for topic in topics:
                self.assertIn(topic["name"], view["topics"])
            self.assertEqual(
                client.get("/api/feed/preferences").json()["topics"][0]["terms"], topics[0]["terms"]
            )

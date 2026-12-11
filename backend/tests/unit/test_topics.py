import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.api.feed import _ranking_context
from backend.config.domains import DEFAULT_DOMAIN, Topic, build_discovery, load_domains
from backend.main import app
from backend.pipeline.refresh import load_sources
from backend.storage.persona import TOPICS, refresh_persona, topics_text
from backend.storage.source_preferences import write_preferences

PHRASELESS = ["Model Evaluation", "AI Agents", "Model Inference"]


def env(tmp: str) -> dict[str, str]:
    # An empty key keeps the judge, and its network calls, out of these tests.
    return {"GCF_DB_PATH": str(Path(tmp) / "feed.sqlite3"), "OPENROUTER_KEY": ""}


class DiscoveryDerivationTest(TestCase):
    def test_every_provider_search_comes_from_the_same_topics(self) -> None:
        topics = [
            Topic(name="AI Agents", terms=["ai agents", "tool use"]),
            Topic(name="Inference", terms=["kv cache", "quantization"]),
            Topic(name="Off", terms=["ignored"], enabled=False),
        ]

        discovery = build_discovery("Demo", topics, ["cs.AI", "cs.LG"])

        # A topic whose name repeats its first term is searched once.
        self.assertEqual(
            [(q.topic, q.query) for q in discovery.queries["hacker_news"]],
            [("AI Agents", "AI Agents"), ("Inference", "Inference"), ("Inference", "kv cache")],
        )
        self.assertEqual(discovery.queries["substack"][0].query, "AI Agents and Inference")
        arxiv = discovery.queries["arxiv"][0].query
        self.assertTrue(arxiv.startswith("(cat:cs.AI OR cat:cs.LG) AND (abs:"))
        self.assertIn('abs:"kv cache"', arxiv)
        self.assertNotIn("ignored", arxiv)
        self.assertEqual(
            discovery.topics,
            {
                "AI Agents": ["AI Agents", "ai agents", "tool use"],
                "Inference": ["Inference", "kv cache", "quantization"],
            },
        )

    def test_the_tavily_query_names_up_to_three_topics(self) -> None:
        names = ["A", "B", "C", "D"]
        topics = [Topic(name=name) for name in names]

        three = build_discovery("Demo", topics).queries["substack"][0].query

        self.assertEqual(three, "A, B, and C")

    def test_an_arxiv_override_replaces_the_derived_clause_and_quotes_are_stripped(self) -> None:
        topics = [
            Topic(name='Say "hi"', terms=[]),
            Topic(name="Own", arxiv_query="ti:evaluation AND abs:agents"),
        ]

        arxiv = build_discovery("Demo", topics, ["cs.CL"]).queries["arxiv"][0].query

        self.assertEqual(arxiv, '(cat:cs.CL) AND (abs:"Say hi" OR (ti:evaluation AND abs:agents))')

    def test_no_enabled_topics_means_nothing_to_search(self) -> None:
        self.assertEqual(build_discovery("Demo", []).queries, {})
        self.assertEqual(build_discovery("Demo", [Topic(name="x", enabled=False)]).queries, {})


class MigrationTest(TestCase):
    def read(self, client: TestClient) -> dict[str, object]:
        response = client.get("/api/feed/preferences")
        self.assertEqual(response.status_code, 200, response.text)
        return dict(response.json())

    def test_saved_concepts_become_topics_and_the_old_discovery_topics_come_along(self) -> None:
        saved = {
            "providers": {},
            "discover": True,
            "concepts": [
                {"name": "My Topic", "phrases": ["my phrase"], "terms": ["mine"]},
                {"name": "Model Evaluation", "phrases": ["my evals"], "terms": []},
            ],
        }
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", env(tmp)),
            TestClient(app) as client,
        ):
            write_preferences(DEFAULT_DOMAIN, json.dumps(saved), 0)

            preferences = self.read(client)

            names = [topic["name"] for topic in preferences["topics"]]  # type: ignore[attr-defined]
            # The reader's own topics keep their order, and the old Discovery topics follow.
            # A concept the reader removed from the defaults, such as LLM Releases, stays removed.
            self.assertEqual(
                names, ["My Topic", "Model Evaluation", "AI Agents", "Model Inference"]
            )
            self.assertNotIn("concepts", preferences)
            mine = preferences["topics"][1]  # type: ignore[index]
            self.assertEqual(mine["phrases"], ["my evals"])
            # A concept borrows the profile's description when it shares the profile's name.
            self.assertIn("Evals and benchmarks", mine["description"])
            self.assertEqual(preferences["topics"][0]["description"], "")  # type: ignore[index]

            # The first save writes the new shape, and later reads no longer merge anything.
            revision = preferences["revision"]
            put = client.put("/api/feed/preferences", json={**preferences, "revision": revision})
            self.assertEqual(put.status_code, 200, put.text)
            kept = [t for t in preferences["topics"] if t["name"] != "AI Agents"]  # type: ignore[attr-defined]
            client.put(
                "/api/feed/preferences",
                json={**preferences, "topics": kept, "revision": put.json()["revision"]},
            )
            again = [t["name"] for t in self.read(client)["topics"]]  # type: ignore[attr-defined]
            self.assertNotIn("AI Agents", again)

    def test_no_saved_concepts_still_means_the_profiles_own_topics(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", env(tmp)),
            TestClient(app) as client,
        ):
            write_preferences(DEFAULT_DOMAIN, json.dumps({"concepts": None}), 0)
            self.assertIsNone(self.read(client)["topics"])

            write_preferences(DEFAULT_DOMAIN, json.dumps({"concepts": []}), 1)
            names = [t["name"] for t in self.read(client)["topics"]]  # type: ignore[attr-defined]
            self.assertEqual(names, PHRASELESS)


class EffectiveTopicsTest(TestCase):
    def test_a_run_searches_the_readers_topics_not_the_profiles(self) -> None:
        refresh = AsyncMock(return_value=([], {}))
        topics = [{"name": "Quantum Agents", "terms": ["qubit routing"], "phrases": ["qubits"]}]
        with (
            TemporaryDirectory() as tmp,
            patch.dict("os.environ", env(tmp)),
            patch("backend.api.feed.refresh_feed", refresh),
            TestClient(app) as client,
        ):
            client.put("/api/feed/preferences", json={"revision": 0, "topics": topics})
            client.post("/api/feed/runs?discover=true", json={})

        self.assertIsNotNone(refresh.await_args)
        discovery = refresh.await_args.args[1]  # type: ignore[union-attr]
        self.assertEqual(
            [q.query for q in discovery.queries["hacker_news"]],
            ["Quantum Agents", "qubit routing"],
        )
        self.assertEqual(list(discovery.topics), ["Quantum Agents"])

    def test_the_keyword_vocabulary_grows_with_the_readers_topics(self) -> None:
        profile = load_domains()[DEFAULT_DOMAIN]
        discovery = build_discovery(
            profile.name, [Topic(name="Quantum Agents", terms=["qubit routing"])]
        )
        with TemporaryDirectory() as tmp, patch.dict("os.environ", env(tmp)):
            context = _ranking_context(DEFAULT_DOMAIN, profile, load_sources(profile), discovery)

        anchors = context.quality.anchors
        self.assertIn("llm", anchors)  # the profile's own base vocabulary
        self.assertIn("qubit routing", anchors)  # the reader's topic
        self.assertEqual(len(anchors), len(set(anchors)))
        self.assertEqual(context.topics, {"Quantum Agents": ["Quantum Agents", "qubit routing"]})


class PersonaTopicsTest(TestCase):
    def test_topics_are_listed_for_the_judge_and_kept_apart_from_what_the_reader_wrote(
        self,
    ) -> None:
        topics = [
            Topic(name="Agents", description="Building them.", terms=["tool use", "planning"]),
            Topic(name="Hidden", enabled=False),
            Topic(name="Bare"),
        ]
        self.assertEqual(
            topics_text(topics), "- Agents: Building them. (also: tool use, planning)\n- Bare"
        )
        self.assertIn("No topics yet", topics_text([]))

        with TemporaryDirectory() as tmp, patch.dict("os.environ", env(tmp)):
            text = refresh_persona("demo", "Demo", "I like depth.", topics=topics_text(topics))
            self.assertIn(f"I like depth.\n\n{TOPICS}\n\n- Agents", text)
            # The reader's section stops at the topics, so they cannot be mistaken for it.
            again = refresh_persona("demo", "Demo", "Seed.", topics="- Changed")
            self.assertIn("I like depth.\n\n## Topics I follow\n\n- Changed", again)
            self.assertNotIn("- Agents", again)

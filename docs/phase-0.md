# Grey Cell Fodder — Phase 0: Fetch and Display

*Feed for the little grey cells.*

> The first build step: integrate the source APIs, fetch top items, store them with raw payloads and metrics, and show them on a web page. **No LLM, no embeddings, no ranking beyond simple sorts.**
>
> **Status:** largely built (11 Dec 2026). §0 lists what is built, what changed from this plan, and what is still open.
> **Estimated effort:** ~5 focused days (1–2 weeks part-time is realistic)
> **Last updated:** 11 Dec 2026
> **Companion doc:** [`initial-plan.md`](initial-plan.md) covers the full idea, roadmap, and strategy.

---

## Table of contents

0. [Implementation status](#0-implementation-status-11-dec-2026)
1. [Goal and what you'll have at the end](#1-goal-and-what-youll-have-at-the-end)
2. [Scope](#2-scope)
3. [Design principles](#3-design-principles)
4. [Sources](#4-sources)
5. [Folder structure](#5-folder-structure)
6. [Key contracts](#6-key-contracts)
7. [Fetching behavior](#7-fetching-behavior)
8. [Step plan](#8-step-plan)
9. [Definition of done](#9-definition-of-done)
10. [Risks and mitigations](#10-risks-and-mitigations)
11. [What Phase 1 builds on](#11-what-phase-1-builds-on)
12. [Inputs needed before starting](#12-inputs-needed-before-starting)

---

## 0. Implementation status (11 Dec 2026)

**Built**
- Four sources: Hacker News, arXiv, Substack (RSS), and YouTube (Data API). Public Substack discovery uses Tavily search (ADR 0015).
- Per-domain refresh with provider limits, saved-target coverage, and opt-in discovery (ADRs 0005–0008).
- SQLite persistence for run history, source settings, saved items, feedback, and the YouTube concept rotation (ADRs 0012–0014, 0016).
- Web app with Feed, Saved, Settings (Sources & limits, Concepts), and Run history.
- Intent lanes, quality gates, and thumbs up and down with a reason (ADR 0021).

**Changed from this plan** (the ADRs are authoritative)
- **Ranking.** This plan allows only simple sorts. The feed now ranks into config-driven intent lanes with quality gates and a repeat filter (ADR 0021), replacing recency plus keyword scoring (ADR 0006). Nothing is learned yet.
- **YouTube.** Uses the Data API with `YOUTUBE_API_KEY`, not keyless channel RSS. Concept searches use `search.list` within a per-run query budget (ADRs 0016, 0019). The earlier "never use search" guidance no longer applies to that budgeted path; see `docs/sources/youtube.md`.
- **Hacker News.** Algolia `search_by_date` with `tags=story` and a query per target, not the front page. Cards link to the HN discussion page.
- **Source keys.** Code keys are the source keys: `hacker_news`, `arxiv`, `substack`, `youtube` (ADR 0020). This plan's `hackernews` and `rss` are the original names.
- **Feedback.** Actions are `open`, `save`, and `unsave` (ADR 0014). Thumbs up and down, with a reason for a downvote, are stored separately in `feed_ratings` (ADR 0021).
- **Storage.** SQLite with a versioned schema (`PRAGMA user_version`), not Alembic. Tables: `feed_runs`, `feed_items`, `feed_item_versions`, `feed_run_items`, `source_preferences`, `feed_saved_items`, `feed_feedback`, `feed_ratings`, `youtube_search_rotation`.
- **Config.** JSON (`sources.json`, `domains.json`), not YAML. `ranking.yaml` is a placeholder.
- **API.** Everything is under `/api/feed/` (see §6.5).
- **Adapters.** Async functions per source, not a `SourceAdapter` class (see §6.1).

**Not built yet** (open against this plan)
- Live per-source progress over SSE. A run returns once its request completes.
- Raw payload storage, metric snapshots (`item_metrics`), per-source cursors, and the `runs`, `run_sources`, and `events` tables.
- An HTTP client with retries, `Retry-After` handling, and ETag / `If-Modified-Since` caching. arXiv has only its own 3-second spacing.
- A User-Agent with a contact email. `.env.example` has no contact key.
- URL canonicalization (`core/urls.py`): no tracking-parameter stripping and no arXiv version stripping.
- A source-health flag.
- `scripts/fetch_once.py`, Alembic migrations, and a `new-migration` recipe.

---

## 1. Goal and what you'll have at the end

### 1.1 Goal
Get real content from real sources onto a screen, with the data model that every later phase depends on, and nothing else.

### 1.2 Why start with no LLM
- The fetch layer gets built and debugged in isolation.
- You see what each source's "top" actually looks like before designing ranking.
- Raw data, engagement snapshots, and your clicks start accumulating from day one.
- Later LLM features have a non-LLM baseline to beat, so you can tell what they add.
- Phase 0 costs nothing in LLM spend.

### 1.3 What it looks like
After Phase 0 you open the page, press **Run**, and scan one merged list.

```
┌─ Grey Cell Fodder ─────────────────────────── [ Run ] ─┐
│ ● hackernews ✓ 60   ● arxiv ✓ 100   ● rss ✓ 12          │
│ ● youtube ✓ 12                                          │
│ Sort: newest | native        Filter: all sources        │
├──────────────────────────────────────────────────────────┤
│ [HN]    Show HN: a small eval harness…    312 pts  4h   │
│                                              👍 👎 ☆    │
│ [arXiv] Paper title…                       cs.CL   2h   │
│                                              👍 👎 ☆    │
│ [RSS]   Post title…                            2h       │
│                                              👍 👎 ☆    │
│ [YT]    Channel: video title…       41k views   1d      │
│                                              👍 👎 ☆    │
└──────────────────────────────────────────────────────────┘
```

The mockup above is the original plan. The built page groups items into intent lanes, shows
why each item was chosen, and has thumbs up and down, bookmark, and open (see §0).

**What you can do at the end of the first week**
- Click Run and see each source's errors and counts once the run finishes (live progress is not built yet).
- Scan a merged feed, filter by source, and sort by newest or each source's native signal.
- Open an item or save it. Each open, save, or unsave is stored with the item's rank position and the ranking version shown.
- Re-run without duplicates: items are upserted per provider and ID. Metric snapshots for recent items are not built yet.

**What is deliberately missing:** summaries, a digest, personalized ranking, clustering, notes, flashcards, visuals. Those start in Phase 1 and later.

---

## 2. Scope

**In scope**
- Adapters for Hacker News, arXiv, RSS (Substack), and YouTube (Data API; channel RSS was dropped).
- SQLite storage of run history, saved items, feedback, and source settings. Raw payloads and metric snapshots are not stored yet (see §0).
- A "Run" button that returns the merged feed for one run.
- A separate `web/` app with a feed view, source filters, and a sort toggle.
- Open, save, and unsave events that record the rank position and ranking version.
- Offline tests against recorded fixtures.

**Out of scope**
LLM calls, embeddings, clustering, learned ranking, Postgres, job queue, auth, Reddit, X, deployment.

---

## 3. Design principles

1. **Raw first, normalize second.** Store each source's raw payload next to the normalized fields so later changes can be replayed offline without refetching. *(Not yet: see §0.)*
2. **Adapters are the only code that knows a source exists.** The core sees `Item` only. Adding Reddit or X later means adding one file.
3. **Idempotent ingestion.** Items are unique on `(source, external_id)` and upserted. Running twice is always safe.
4. **Append, never overwrite, engagement.** Each metric reading is a new snapshot row, which enables velocity ranking in Phase 1. *(Not yet: see §0.)*
5. **Fail partially and visibly.** One broken source never fails the run. Each source reports status, counts, error, and duration.
6. **Polite by default.** One shared rate limiter per source, a User-Agent with a contact email, ETag caching, retries that honor `Retry-After`. *(Partly built: see §0.)*
7. **Config over code.** Pinned feeds, channels, and categories live in config files (JSON in practice; see §6.4).
8. **Log what future ranking and evals will need.** Every event records item, run, rank position, and ranker version shown. Position matters because users click higher items more regardless of quality.
9. **Boring tech.** SQLite, one backend process, no queue, no vector DB. Add each only when a phase needs it.
10. **Test adapters offline** against recorded fixtures, so tests don't depend on live APIs or quota.

---

## 4. Sources

| Source | How to fetch | Native "top" signal | Notes |
|---|---|---|---|
| Hacker News (`hacker_news` in code) | Algolia `search_by_date` with `tags=story`, one query per target; no key | none stored yet (points and comments are not fetched) | Easiest; built first. (Not "HackerRank", which is a different site.) |
| arXiv (`arxiv`) | Atom API, one query per target (`search_query`, newest first) | none (recency only) | 1 request / 3 s, single connection, 30,000-result cap per query; 429s reported even within the limit, so cache and honor `Retry-After` (caching not built yet) |
| Substack / RSS (`substack` in code) | Per-publication `/feed`; public discovery via Tavily (ADR 0015) | none (recency only) | Saved publications are added in Settings |
| YouTube (`youtube`) | YouTube Data API v3: uploads playlist for channels, `search.list` for concept searches, `videos.list` for display stats | views, likes, comments (display only) | Needs `YOUTUBE_API_KEY`. Quota and budget: see `docs/sources/youtube.md` |

**Deferred:** HF Daily Papers (undocumented endpoint; Phase 1), Reddit (OAuth setup; recheck current terms), X (pay-per-use, about $0.005 per post read), GitHub releases and trending.

---

## 5. Folder structure

The tree below is the layout as built on 11 Dec 2026. The original plan had `models/domain.py`, `models/tables.py`, `core/http.py`, `storage/repo.py`, and `pipeline/run.py`; those were not built under those names (see §0).

```
grey-cell-fodder/
├── README.md
├── AGENTS.md                 # rules for AI agents working here
├── STATUS.md                 # current phase, next tasks, open decisions
├── justfile                  # install, dev, test, lint, check (no make on Windows)
├── pyproject.toml            # Ruff and mypy settings (repository root)
├── requirements.txt          # runtime packages
├── requirements-dev.txt      # lint, typing, and hook tools
├── .pre-commit-config.yaml
├── .github/workflows/ci.yml  # ruff, mypy, unittest
├── .env                      # gitignored; real keys
├── .env.example              # committed; YouTube and Tavily key names
├── docs/
│   ├── initial-plan.md       # the full idea and roadmap
│   ├── phase-0.md            # this document
│   ├── decisions/            # ADRs 0001–0019
│   └── sources/              # one note per source: endpoint, limits, quirks
├── experimentation/          # scratch notebooks (not part of the app)
├── backend/
│   ├── main.py               # FastAPI app: routers, static mount (keep thin)
│   ├── api/feed.py           # all /api/feed/* routes
│   ├── config/               # sources.json, domains.json, ranking.yaml, domains.py
│   ├── model/                # Pydantic models: content, sources, youtube_discovery
│   ├── models/               # empty placeholder package
│   ├── core/                 # placeholder (docstring only)
│   ├── pipeline/             # refresh.py, ranking.py, youtube_discovery.py
│   ├── sources/              # hacker_news, arxiv, substack, youtube, tavily, _feed_parser
│   ├── storage/              # db.py, run_history.py, feedback.py, source_preferences.py
│   ├── migrations/           # empty placeholder (no Alembic yet)
│   ├── scripts/              # empty placeholder
│   ├── data/                 # gitignored: feed.sqlite3
│   └── tests/unit/           # unittest suite and fixtures
└── web/                      # index.html, styles.css, js/
```

**Structure notes**
- **Models.** `backend/model/` holds the Pydantic models in use. The plan's split between data in flight and data at rest was not adopted: storage code writes SQL directly in `storage/` modules.
- **One file per source** until a source needs more (for example YouTube transcripts), then promote it to a folder.
- **`main.py` stays thin:** it wires routers and the static mount and nothing else.
- **`core/`** is a placeholder. Shared HTTP, rate-limit, and URL helpers are still to come (§0).
- **`storage/`, `pipeline/`, `api/`** separate saving data, running the fetch, and exposing it to `web/`.
- **`.env.example`** documents key names (`YOUTUBE_API_KEY`, `TAVILY_*`) without committing secrets.
- **Flat layout.** `backend/` is the import root for modules (`sources.arxiv`, `storage.db`), but the app runs from the repository root as `backend.main:app`. Use `just` or the README commands (ADR 0010).

**Frontend:** `web/` is plain `index.html`, `styles.css`, and ES modules in `web/js/`. FastAPI serves it with `StaticFiles(..., html=True)` mounted at `/` after the API routes, so there is one process, one origin, no build step, and no CORS. Revisit a framework only if Phase 3 UI work outgrows it (ADR 0003).

---

## 6. Key contracts

### 6.1 Adapter interface (as built)
```python
async def fetch_hacker_news(target: SourceTarget, client: httpx.AsyncClient) -> list[ContentItem]: ...
```
Each source is an async function in `backend/sources/` that takes a `SourceTarget` and a shared `httpx.AsyncClient` and returns `ContentItem`s. The planned `SourceAdapter` protocol, with cursors and a `FetchResult`, is not built. Changing the adapter contract needs approval (AGENTS.md).

### 6.2 Item (domain model)
Implemented as `ContentItem` in `backend/model/content.py`: `provider`, `external_id`, `content_type`, `title`, `url`, `published_at` (UTC), `cover_url`, `snippet`, `discovery_topic`, and `youtube_statistics`. It has no `lane`, `metrics`, or `raw` field yet. The plan's fields were `source`, `external_id`, `canonical_url`, `title`, `author`, `published_at` (UTC), `snippet`, `lane` (`pinned` | `discovery`), `metrics`, and `raw`.

### 6.3 Tables (as built)

| Table | Purpose and key columns |
|---|---|
| `feed_runs` | Completed runs per domain: time, Discover setting, coverage, `ranker_version`, YouTube search summary (ADR 0012, 0016) |
| `feed_items` | One identity per provider and external ID |
| `feed_item_versions` | Immutable display versions of an item. Runs and bookmarks reference them, so later edits never rewrite history |
| `feed_run_items` | Ordered results per run, pointing at item versions |
| `source_preferences` | One settings record per domain: activation, limits, kept targets, Discover toggle, revision (ADR 0013) |
| `feed_saved_items` | Saved items per domain (ADR 0014) |
| `feed_feedback` | Append-only `open`, `save`, and `unsave` events with run, position, `ranker_version`, surface, and source filter (ADR 0014) |
| `feed_ratings` | Append-only thumbs up and down with an optional reason, plus run, position, lane, and `ranker_version` (ADR 0021) |
| `youtube_search_rotation` | Per-domain rotation so concept searches take turns (ADR 0016) |

**Planned but not built:** `item_metrics`, `runs`, `run_sources`, `source_cursors`, `events`, and any raw payload table. The schema version lives in `PRAGMA user_version` (`db.py`): version 2 adds source settings, version 3 adds saved and feedback tables, version 5 adds `feed_ratings` and the lane and reasons columns on `feed_run_items`.

### 6.4 Config (as built)

Provider defaults and the target catalog live in `backend/config/sources.json`. Domain profiles live in `backend/config/domains.json`, which holds each domain's default targets, YouTube concepts, and discovery topics and queries (ADRs 0007, 0016). Shape of one domain, abbreviated:

```json
{
  "ai-engineering": {
    "name": "AI Engineering",
    "targets": {},
    "youtube_concepts": [
      { "name": "Context Engineering", "phrases": ["..."], "terms": ["..."] }
    ],
    "discovery": {
      "topics": { "Model evaluation": ["model evaluation", "evals"] },
      "queries": { "hacker_news": { "AI engineering": "LLM" } }
    }
  }
}
```

`backend/config/ranking.yaml` is a placeholder for Phase 1 weights.

### 6.5 API (as built)

Everything is under `/api/feed/` unless noted. Domain-scoped routes read the active domain from the request.

- `GET /api/feed/domains`: domain profiles.
- `GET /api/feed/sources`: the source catalog for the active domain.
- `GET /api/feed/preferences`, `PUT /api/feed/preferences`: saved source settings with a revision check (ADR 0013).
- `POST /api/feed/preferences/import`: one-time import of browser settings (ADR 0013).
- `GET /api/feed/substack/publications`: public profile lookup (ADR 0009).
- `POST /api/feed/refresh`: one run. Returns the feed items. There is no progress stream (see §0).
- `GET`, `POST`, `DELETE /api/feed/runs`: list, store, and clear run history (ADR 0012).
- `GET /api/feed/saved`: saved items (ADR 0014).
- `POST /api/feed/feedback`: `open`, `save`, and `unsave` events with run, position, ranker version, and surface (ADR 0014).
- `GET`, `POST /api/feed/ratings`: the latest verdict per item, and a thumbs up or down with an optional reason (ADR 0021).
- `GET /health` and `GET /api/health`: liveness check (not under `/api/feed`).
- `web/` is served as static files at `/` (ADR 0003), so there is one process and one origin.

---

## 7. Fetching behavior

- **Two lanes, as built.** *Saved targets* (selected publications, channels, search targets, and arXiv queries) are fetched for every active run. *Discovery* (Hacker News, arXiv, and YouTube queries from the domain profile, plus Tavily Substack search) runs when Discover is on. Both share each provider's limit (ADRs 0006, 0008).
- **Incremental runs.** One cursor per source, so each click only processes what is new. *(Not built: each run fetches its current window.)*
- **Snapshot engagement over time.** Re-fetch metrics for items under ~48h old and append a row to `item_metrics` each time. *(Not built; see §0.)*
- **Canonicalize URLs.** Strip tracking parameters, resolve redirects, normalize arXiv IDs. *(Not built; see §0.)*
- **Be a polite client.** User-Agent with a contact email, one request queue per source, per-source cache TTLs, ETag / `If-Modified-Since`, retries that honor `Retry-After`. *(Only arXiv's 3-second spacing is built.)*
- **Fail partially.** Log per-source success and latency; mark a source unhealthy after repeated failures. *(Per-source errors are reported in the run; latency and health flags are not stored.)*

---

## 8. Step plan

_These checkboxes predate the current build and are not maintained. §0 is the status of record._

### Day 1: skeleton (foundation done)
- [x] Repo, folder tree, `uv` on Python 3.12, ruff, mypy, pytest, pre-commit, CI, `just`
- [x] `AGENTS.md`, `STATUS.md`, ADRs 0001-0003, per-source notes
- [ ] `settings.py`, logging, SQLite engine in WAL mode
- [ ] Domain models and Alembic migration for the Phase 0 tables

### Day 2: first vertical slice (Hacker News)
- [ ] HTTP client (User-Agent, timeouts, retries, ETag) and per-source rate limiter
- [ ] Hacker News adapter, `repo.upsert_items`, `add_snapshots`
- [ ] `backend/scripts/fetch_once.py` to run one adapter from the terminal
- [ ] Fixture-based tests for `normalize()` and an upsert idempotency test

### Day 3: more sources and the pipeline
- [ ] arXiv (shared limiter, `Retry-After` handling) and RSS adapters
- [ ] `core/urls.py`: strip tracking params, resolve redirects, normalize arXiv IDs
- [ ] `pipeline/run.py`: concurrent across sources, serialized within each, collects `SourceResult`s even when some fail

### Day 4: YouTube and the API
- [ ] YouTube adapter via channel RSS; verify RSS fields against a fixture, fall back to Data API stats if absent; request counts in `run_sources`
- [ ] FastAPI routers: `/api/runs` with lock, SSE progress stream, `/api/items`
- [ ] Integration test: `run_all` with a failing fake adapter still completes

### Day 5: web app and wrap-up
- [ ] Feed list in `web/`: source badges, age, native metrics, per-source filters, sort toggle; Run button with live progress via `EventSource`
- [ ] 👍 / 👎 / open / save buttons posting to `/api/events` with position and ranker version
- [x] README, one `docs/sources/*.md` note per source
- [ ] Run the Definition of Done checks

---

## 9. Definition of done

- [x] `just check` passes offline (ruff, mypy, pytest)
- [ ] One click fetches all enabled sources and shows progress live (live progress is not built; see §0)
- [ ] Re-running adds no duplicates. Appending a new metrics snapshot for recent items is not built yet (see §0)
- [ ] A source with a bad URL or timeout shows an error row but doesn't break the run
- [ ] Each source reports request count, duration, and items new/updated
- [ ] Every feedback click creates a `feed_feedback` row (`open`, `save`, or `unsave`) with position and ranker version
- [ ] I can scan the page in a couple of minutes and tell which sources earn their place

_The first item says pytest, but the suite runs under `unittest` (`just test`, ADR 0010)._

---

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| arXiv 429s despite staying under the limit | Shared queue, caching, honor `Retry-After`, fetch less often (the shared queue is in place; caching and `Retry-After` are not) |
| YouTube quota exhaustion | Per-run search budget (ADR 0016); batched `videos.list`; display stats are optional |
| Missing `published` dates skew recency sorting | Fall back to `updated`, then `fetched_at`, and record that the date is estimated |
| Scope creep into ranking or LLM work | Phase 0 exits when the page works and feedback is logged. Heuristic recency and topic scoring (ADR 0006) shipped early; learned ranking and LLM work did not |

---

## 11. What Phase 1 builds on

- `item_metrics` snapshots → velocity-based ranking *(not built yet)*
- Stored raw payloads → offline replay of ranking variants *(not stored yet)*
- `feed_feedback` events with position and ranker version → labels for evaluating rankers (NDCG@10, precision@10)
- `backend/config/ranking.yaml` → versioned weights and per-source recency decay *(placeholder)*

---

## 12. Inputs needed before starting

- [ ] **Pinned lists:** 5-10 Substacks and YouTube channel IDs to seed the defaults. Current defaults are in `backend/config/sources.json`; user targets are added in Settings.
- [ ] **Contact email** for the User-Agent. Not built yet; `.env.example` has no key for it.
- [x] **Runtime:** Python 3.12 via `uv`. YouTube needs `YOUTUBE_API_KEY` (see §4).
- [x] **Decision on `web/` stack:** vanilla HTML/CSS/JS served by FastAPI ([ADR 0003](decisions/0003-vanilla-web.md))
- [x] **GitHub remote:** private repository configured as the project remote

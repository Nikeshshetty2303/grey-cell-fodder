# Grey Cell Fodder — Phase 0: Fetch and Display

*Feed for the little grey cells.*

> The first build step: integrate the source APIs, fetch top items, store them with raw payloads and metrics, and show them on a web page. **No LLM, no embeddings, no ranking beyond simple sorts.**
>
> **Status:** in progress — foundation done, schema next
> **Estimated effort:** ~5 focused days (1–2 weeks part-time is realistic)
> **Last updated:** 13 Nov 2026
> **Companion doc:** [`initial-plan.md`](initial-plan.md) covers the full idea, roadmap, and strategy.

---

## Table of contents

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
After Phase 0 you open the page, press **Run**, watch each source report in, and scan one merged list.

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

**What you can do at the end of the first week**
- Click Run and see per-source progress, including errors and request counts.
- Scan a merged feed, filter by source, and sort by newest or each source's native signal.
- Open an item, or mark it 👍 / 👎 / saved. Each click is stored with the item's rank position and the sorting used.
- Re-run without duplicates: items are updated, and recent items get a new metrics snapshot.

**What is deliberately missing:** summaries, a digest, personalized ranking, clustering, notes, flashcards, visuals. Those start in Phase 1 and later.

---

## 2. Scope

**In scope**
- Adapters for Hacker News, arXiv, RSS (Substack), and YouTube (channel RSS).
- SQLite storage of raw payloads, normalized items, and append-only metric snapshots.
- A "Run" button with live per-source progress.
- A separate `web/` app with a feed view, source filters, and a sort toggle.
- Feedback buttons that log events with rank position and ranker version.
- Offline tests against recorded fixtures.

**Out of scope**
LLM calls, embeddings, clustering, learned ranking, Postgres, job queue, auth, Reddit, X, deployment.

---

## 3. Design principles

1. **Raw first, normalize second.** Store each source's raw payload next to the normalized fields so later changes can be replayed offline without refetching.
2. **Adapters are the only code that knows a source exists.** The core sees `Item` only. Adding Reddit or X later means adding one file.
3. **Idempotent ingestion.** Items are unique on `(source, external_id)` and upserted. Running twice is always safe.
4. **Append, never overwrite, engagement.** Each metric reading is a new snapshot row, which enables velocity ranking in Phase 1.
5. **Fail partially and visibly.** One broken source never fails the run. Each source reports status, counts, error, and duration.
6. **Polite by default.** One shared rate limiter per source, a User-Agent with a contact email, ETag caching, retries that honor `Retry-After`.
7. **Config over code.** Pinned feeds, channels, and categories live in YAML.
8. **Log what future ranking and evals will need.** Every event records item, run, rank position, and ranker version shown. Position matters because users click higher items more regardless of quality.
9. **Boring tech.** SQLite, one backend process, no queue, no vector DB. Add each only when a phase needs it.
10. **Test adapters offline** against recorded fixtures, so tests don't depend on live APIs or quota.

---

## 4. Sources

| Source | How to fetch | Native "top" signal | Notes |
|---|---|---|---|
| Hacker News (`hackernews`) | Algolia API, one request for the front page, no key | points, comments | Easiest; build first. (Not "HackerRank", which is a different site.) |
| arXiv (`arxiv`) | Atom API, one query for all three categories, newest first | none (recency only) | 1 request / 3 s, single connection, 30,000-result cap per query; 429s reported even within the limit, so cache and honor `Retry-After` |
| Substack / RSS (`rss`) | Per-publication `/feed` | none (recency only) | Pinned list supplied by me |
| YouTube (`youtube`) | Channel RSS (`feeds/videos.xml?channel_id=...`) | views, likes (if present in RSS) | No API key, no quota. Verify fields on day 1; fall back to Data API stats (1 unit per 50 IDs) if absent |

**Deferred:** HF Daily Papers (undocumented endpoint; Phase 1), Reddit (OAuth setup; recheck current terms), X (pay-per-use, about $0.005 per post read), GitHub releases and trending.

---

## 5. Folder structure

Top level follows my own layout (`docs`, `backend`, `web`, `.env`, `README`), with the backend filled in below.

```
grey-cell-fodder/
├── README.md
├── AGENTS.md                 # rules for AI agents working here
├── STATUS.md                 # current phase, next tasks, open decisions
├── justfile                  # dev, test, lint, db tasks (no make on Windows)
├── .pre-commit-config.yaml
├── .github/workflows/ci.yml  # ruff, mypy, pytest
├── .env                      # gitignored; real keys
├── .env.example              # committed; CONTACT_EMAIL today
├── .gitignore                # .env, backend/data/, .venv, caches
├── docs/
│   ├── initial-plan.md       # the full idea and roadmap
│   ├── phase-0.md            # this document
│   ├── decisions/            # short ADRs: 0001-sqlite-first.md, ...
│   └── sources/              # one note per source: endpoint, limits, quirks
├── backend/
│   ├── pyproject.toml        # uv-managed; ruff, pytest, mypy config
│   ├── main.py               # FastAPI app: routers, static mount (keep thin)
│   ├── settings.py           # pydantic-settings, reads .env
│   ├── config/
│   │   ├── sources.yaml      # pinned feeds/channels/categories + per-source settings
│   │   └── ranking.yaml      # placeholder; used from Phase 1
│   ├── models/
│   │   ├── domain.py         # Pydantic: Item, MetricSnapshot, SourceResult, RunSummary
│   │   └── tables.py         # SQLAlchemy 2.0 tables
│   ├── sources/
│   │   ├── base.py           # SourceAdapter protocol, Cursor
│   │   ├── registry.py       # name -> adapter, built from sources.yaml
│   │   ├── hackernews.py
│   │   ├── arxiv.py
│   │   ├── rss.py            # Substack and generic feeds
│   │   └── youtube.py        # channel RSS now, Data API later; promote to a folder if it grows
│   ├── core/
│   │   ├── http.py           # httpx wrapper: User-Agent, timeouts, retries, ETag cache
│   │   ├── ratelimit.py      # per-source limiter (arXiv: 1 request / 3 s)
│   │   └── urls.py           # URL canonicalization, arXiv ID normalization
│   ├── storage/
│   │   ├── db.py             # engine, session, SQLite WAL mode
│   │   └── repo.py           # upsert_items, add_snapshots, cursors, log_event
│   ├── pipeline/
│   │   └── run.py            # run_all(): fan out, collect SourceResults, persist
│   ├── api/
│   │   ├── items.py          # GET /api/items
│   │   ├── runs.py           # POST /api/runs, GET /api/runs/{id}/stream (SSE)
│   │   └── events.py         # POST /api/events (feedback)
│   ├── migrations/           # Alembic
│   ├── scripts/
│   │   └── fetch_once.py     # run one adapter, print items (debug tool)
│   ├── data/                 # gitignored: greycell.db, http cache
│   └── tests/
│       ├── fixtures/         # recorded responses per source
│       ├── unit/             # urls, per-adapter normalize()
│       └── integration/      # upsert idempotency, run_all with fake adapters
└── web/                      # static: index.html, styles.css, js/ — served by FastAPI
```

**Structure notes**
- **Two kinds of model, two files.** `models/domain.py` holds Pydantic classes describing data moving through the pipeline; `models/tables.py` holds SQLAlchemy classes describing what is stored. They look alike but change for different reasons.
- **One file per source** until a source needs more (for example YouTube transcripts), then promote it to a folder.
- **`main.py` stays thin:** it wires routers and the static mount and nothing else.
- **`core/`** holds the plumbing every source shares (HTTP client, rate limiter, URL cleanup).
- **`storage/`, `pipeline/`, `api/`** separate saving data, running the fetch, and exposing it to `web/`.
- **`.env.example`** documents key names without committing secrets.
- **Flat layout means `backend/` is the import root.** Modules import as `sources.arxiv`, `core.http`, and tests rely on `pythonpath = ["."]` in `pyproject.toml`. Run commands from `backend/`, or use `just`, which passes `--directory backend`.

**Frontend:** `web/` is plain `index.html`, `styles.css`, and ES modules in `web/js/`. FastAPI serves it with `StaticFiles(..., html=True)` mounted at `/` after the API routes, so there is one process, one origin, no build step, and no CORS. The browser's `EventSource` handles the SSE stream and `fetch` handles the JSON API. Revisit a framework only if Phase 3 UI work outgrows it (ADR 0003).

---

## 6. Key contracts

### 6.1 Adapter interface
```python
class SourceAdapter(Protocol):
    name: str
    async def fetch(self, cursor: Cursor | None) -> FetchResult: ...
    # FetchResult: items (normalized), next_cursor, quota_used; raw payload kept on each Item
```

### 6.2 Item (domain model)
`source`, `external_id`, `canonical_url`, `title`, `author`, `published_at` (UTC), `snippet`, `lane` (`pinned` | `discovery`), `metrics` (small shared vocabulary: `score`, `comments`, `views`, `likes`, plus source-specific extras), `raw`.

### 6.3 Tables

| Table | Purpose and key columns |
|---|---|
| `items` | Unique `(source, external_id)`, canonical URL, title, author, published_at, fetched_at, snippet, lane, raw JSON |
| `item_metrics` | Append-only: `item_id`, `captured_at`, metrics JSON |
| `runs` | `id`, started_at, finished_at, status, trigger |
| `run_sources` | `run_id`, source, status, items_new, items_updated, duration_ms, error, quota_used |
| `source_cursors` | source, key, value, updated_at |
| `events` | ts, item_id, type (`open`/`up`/`down`/`save`/`skip`), `run_id`, `rank_position`, `ranker_version` |

### 6.4 Config sketch (`backend/config/sources.yaml`)
```yaml
hackernews: {enabled: true, mode: front_page, limit: 60}
arxiv:      {enabled: true, categories: [cs.AI, cs.CL, cs.LG], max_results: 100}
rss:
  feeds:
    - {name: example-substack, url: https://example.substack.com/feed, lane: pinned}
youtube:
  enabled: true
  channels: [UCxxxxxxxx]      # channel RSS; no API key, no quota
  max_videos_per_channel: 15
```

### 6.5 API
- `POST /api/runs` starts a run in-process (one at a time, guarded by a lock) and returns a `run_id`.
- `GET /api/runs/{id}/stream` streams per-source progress as SSE.
- `GET /api/items?sort=newest|native&source=...` returns items with their latest metrics.
- `POST /api/events` records feedback with the position and ranker version shown. In Phase 0 the ranker version is `"recency"` or `"native"`.
- `web/` is served as static files by the backend (ADR 0003), so there is no CORS config and no dev proxy: `just dev` starts one process.

---

## 7. Fetching behavior

- **Two lanes.** *Pinned* (chosen feeds, channels, arXiv categories) is always pulled, new since the cursor. *Discovery* is "top of the source" (HN front page, HF Daily Papers).
- **Incremental runs.** One cursor per source, so each click only processes what is new.
- **Snapshot engagement over time.** Re-fetch metrics for items under ~48h old and append a row to `item_metrics` each time. Growth rate is a stronger signal than a raw total, and it can't be computed later if history isn't stored.
- **Canonicalize URLs.** Strip tracking parameters, resolve redirects, normalize arXiv IDs. Cross-source matching depends on this.
- **Be a polite client.** User-Agent with a contact email, one request queue per source, per-source cache TTLs, ETag / `If-Modified-Since`, retries that honor `Retry-After`. Record request counts per source; Phase 0's YouTube channel RSS consumes no API quota.
- **Fail partially.** Log per-source success and latency; mark a source unhealthy after repeated failures.

---

## 8. Step plan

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
- [ ] One click fetches all enabled sources and shows progress live
- [ ] Re-running adds no duplicates and appends a new metrics snapshot for recent items
- [ ] A source with a bad URL or timeout shows an error row but doesn't break the run
- [ ] Each source reports request count, duration, and items new/updated
- [ ] Every feedback click creates an `events` row with position and ranker version
- [ ] I can scan the page in a couple of minutes and tell which sources earn their place

---

## 10. Risks and mitigations

| Risk | Mitigation |
|---|---|
| arXiv 429s despite staying under the limit | Shared queue, caching, honor `Retry-After`, fetch less often |
| YouTube RSS fields or format change | Verify fields against a fixture on day 1; fall back to Data API stats; source-health flag |
| Missing `published` dates skew recency sorting | Fall back to `updated`, then `fetched_at`, and record that the date is estimated |
| Scope creep into ranking or LLM work | Phase 0 exits when the page works and events are logged; ranking starts in Phase 1 |

---

## 11. What Phase 1 builds on

- `item_metrics` snapshots → velocity-based ranking
- Stored raw payloads → offline replay of ranking variants
- `events` with position and ranker version → labels for evaluating rankers (NDCG@10, precision@10)
- `backend/config/ranking.yaml` → versioned weights and per-source recency decay

---

## 12. Inputs needed before starting

- [ ] **Pinned lists:** 5-10 Substacks and YouTube channel IDs to seed `sources.yaml`
- [ ] **Contact email** for the User-Agent, in `.env`
- [x] **Runtime:** Python 3.12 via `uv`; no YouTube API key needed in Phase 0
- [x] **Decision on `web/` stack:** vanilla HTML/CSS/JS served by FastAPI ([ADR 0003](decisions/0003-vanilla-web.md))
- [ ] **GitHub remote:** run `gh auth login`, then create the private repo `grey-cell-fodder`

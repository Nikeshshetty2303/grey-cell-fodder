# Grey Cell Fodder — Initial Plan

*Feed for the little grey cells.*

> A personal, on-demand feed and learning system for AI engineering content. It fetches from sources I choose, ranks by what matters to me, presents the important updates, and helps me actually learn them.
>
> **Status:** Phase 0 is largely built. `phase-0.md` §0 has the current state and the deviations from this plan.
> **Last updated:** 11 Dec 2026
> **Companion doc:** [`phase-0.md`](phase-0.md) describes the first build step in detail.

---

## Table of contents

1. [The idea](#1-the-idea)
2. [A day with Grey Cell Fodder](#2-a-day-with-grey-cell-fodder)
3. [Guiding principles](#3-guiding-principles)
4. [The three layers](#4-the-three-layers)
5. [Scope](#5-scope)
6. [Architecture overview](#6-architecture-overview)
7. [Tech stack](#7-tech-stack)
8. [Data model](#8-data-model)
9. [Fetching strategy](#9-fetching-strategy)
10. [Ranking strategy](#10-ranking-strategy)
11. [LLM layer](#11-llm-layer)
12. [Evals and quality harness](#12-evals-and-quality-harness)
13. [Roadmap](#13-roadmap)
14. [Cost estimate](#14-cost-estimate)
15. [Prior art and references](#15-prior-art-and-references)
16. [Risks](#16-risks)
17. [Decisions](#17-decisions)

---

## 1. The idea

### 1.1 Problem
Finding good resources on new AI tech is hard. Papers, X threads, YouTube videos, Reddit debates, and newsletters pile up, and I end up scrolling without reading or learning. Existing feeds optimize for engagement, not for what I need to know next.

### 1.2 The pitch
Grey Cell Fodder is a tool I run on demand. One click fetches the latest from sources I trust (plus some general discovery), ranks it by what matters to me, and shows me the few things worth my time. Each item can be summarized, visualized, researched further, turned into notes, and tested back to me as flashcards. What I learn flows back into the next day's ranking.

It is a feed reader, a research assistant, and a study tool, built as one loop.

### 1.3 Goals
- Stay current and upskill as an AI engineer by reading the right things and retaining them.
- Get hands-on practice building a quality harness, context engineering, prompt writing, and evals. This is a pet project where each of my learnings becomes a feature.
- Keep it cheap and under control: on demand, with token spend I can see and cap.

### 1.4 Who it is for
Me, as a single user, running it locally first. A general-purpose version is a later possibility, not a goal.

### 1.5 Success looks like
- I open it most mornings and find something worth reading within a couple of minutes.
- Ranking measurably improves as I give feedback.
- What I read turns into notes and retained knowledge, not just a longer reading list.
- I can explain, with numbers, what each LLM-powered feature adds over the non-LLM baseline and what it costs.

---

## 2. A day with Grey Cell Fodder

This is the target experience for the finished system, not what exists today.

**Morning.** I open the app and press **Run**. Progress streams in per source: Hacker News done, Hugging Face Daily Papers done, arXiv done, my pinned YouTube channels and Substacks done. About a minute later the feed is ready.

**The digest.** At the top, a short "what changed this week" summary covers the major advances: a new eval technique, a framework release, a paper getting attention. Every claim links back to its source.

**The ranked list.** Below it, a ranked list of Entities. Each Entity bundles everything about one topic: the paper, the thread discussing it, the video explaining it, the Reddit debate. Next to each is a plain reason for its rank ("trusted source, rising fast, close to your recent reading").

**Going deeper.** I open an Entity and read a tiered summary: a TL;DR, then detail, then a deep dive. If I want more, "research further" runs a bounded investigation. If the concept is hard to picture, I ask for a visual: a quick SVG, an interactive HTML explainer, or narrated slides.

**Making it stick.** I jot a note on the Entity. Later the system turns my notes into flashcards and a short quiz, and asks me to explain a concept back in my own words and grades it.

**Evening.** A daily HTML report shows what I read, noted, and got right or wrong. It updates my persona, so tomorrow's feed boosts my gaps and mutes what I've already mastered.

---

## 3. Guiding principles

1. **Curated first, general later.** Start with AI engineering content from sources I choose. Pinned accounts, channels, and publications are always pulled.
2. **On demand, not always on.** A button click runs the pipeline. No background crawling, no wasted fetches, no surprise token spend.
3. **Measure before optimizing.** A non-LLM baseline comes before any LLM feature, so I can tell what the LLM adds.
4. **Cheap model first, strong model last.** Triage on the cheapest model, escalate only for the top slice.
5. **Workflows, not agents,** for fetching and presenting. A real agent loop is only for "research further".
6. **Keep the raw data.** Store raw payloads, metric history, and every feedback event so rankers can be replayed offline.
7. **Everything is versioned.** Prompts, ranking weights, and the persona are versioned so any change is traceable.
8. **Grounded output.** Every summary claim links to a source span.
9. **Learning closes the loop.** What I master and what I miss feeds back into ranking.
10. **Cut scope rather than half-build layers.** A thin end-to-end slice beats three shallow layers.

---

## 4. The three layers

### 4.1 Extract
- **Sources:** YouTube, Reddit, X, Substack, arXiv; later Hacker News, GitHub releases, Hugging Face Daily Papers.
- **Pinned vs discovery:** pinned sources are always pulled. Discovery is the top of each source plus general search.
- **Ranking inputs:** visits, likes, references elsewhere, trusted sources, and later my learned preferences (`persona.md`).
- **Run model:** triggered by a click, incremental via per-source cursors.

### 4.2 Present
- **Digest:** the major advances summarized, framed as "what changed".
- **Ranked entity list:** an Entity is a cluster of items about the same thing across sources.
- **Per-entity views:** tiered summaries (TL;DR, detail, deep dive) with source-span citations.
- **Visualization:** narrative or explanatory visuals generated on demand, in cost tiers: SVG, interactive HTML, narrated slides, then video.
- **Concept graph:** a correlation matrix relating concepts across entities, with shared stories and summaries.
- **Research further:** a bounded deep-dive loop on any entity.

### 4.3 Grasp
- **Notes** per entity with backlinks, and a way to combine notes across entities.
- **Retention:** flashcards and quizzes with spaced repetition.
- **Playground:** explain-it-back grading, runnable mini-notebooks, build-a-small-demo challenges.
- **Gamification:** streaks and a concept mastery map.
- **Daily HTML report** of what I read, noted, and got right or wrong, which updates the persona.

### 4.4 The feedback loop
Grasp feeds Extract. Notes, quiz results, and the daily report update the persona, so ranking learns what I have mastered (deprioritize) and where my gaps are (boost). This is what turns a feed reader into a learning system.

---

## 5. Scope

### 5.1 In scope (whole project)
- Single-user personal tool, run locally first.
- Sources listed in 4.1, added incrementally.
- Non-LLM fetching and ranking first, then an LLM layer on top.
- Notes, spaced repetition, and a daily report.
- An eval and cost-tracking harness as a first-class feature.

### 5.2 Out of scope (for now)
- Multi-user accounts, auth, sharing, or a public product.
- A background scheduler or always-on crawler.
- Scraping that violates a source's terms. X is optional and gated on cost.
- Training custom models (a small classifier on my own labels is fine).
- Mobile apps.

### 5.3 Assumptions
- About 8-10 hours a week of build time, so all timings are rough.
- Python backend, SQLite first, Postgres later.
- API prices and limits as of Nov 2026; they change, so recheck before relying on them.

### 5.4 Scope by phase

| Phase | In scope | Explicitly not yet |
|---|---|---|
| 0 | Adapters, raw + normalized storage, web feed, run progress, feedback logging | Any LLM, embeddings, ranking beyond sort toggles |
| 1 | Metric snapshots, non-LLM ranking, offline eval harness | LLM calls, clustering |
| 2 | LLM triage/judge/summaries/digest, Entities, persona | Notes, flashcards |
| 3 | Grasp: notes, spaced repetition, grader, daily report | Concept graph, video |
| 4 | Concept graph, visualization tiers, playground, X, deployment | Multi-user |

---

## 6. Architecture overview

```
web (separate app) ──JSON API + SSE progress──▶ backend (FastAPI)
                                                    │
                    ┌───────────────────────────────┼───────────────────┐
              Pipeline runner                 Grasp services       Viz generator
         (fetch→normalize→cluster→rank)    (notes, SRS, quizzes)  (SVG/HTML/slides)
                    │                               │                   │
                    └───────────▶ LLM gateway ◀─────┴───────────────────┘
                           (model routing, token budget,
                            caching, tracing, prompt versions)
                    │
              SQLite → Postgres + pgvector
              (items, metrics, entities, concepts,
               events, notes, cards, persona versions)
```

**Core concepts**
- **Item:** one raw thing from one source (tweet, post, video, article, paper).
- **Entity:** a cluster of Items about the same subject. Ranking, summaries, notes, and visuals all attach here (from Phase 2).
- **Event:** any feedback signal (open, up, down, save, skip) with the rank position and ranker version shown.
- **Persona:** a versioned, LLM-readable summary of my interests, mastered concepts, and topics to avoid, plus structured weights.

**Pipeline stages:** fetch → normalize → dedupe/cluster → score and rank → present.

---

## 7. Tech stack

| Layer | Choice | Notes |
|---|---|---|
| Language / API | Python 3.12, `uv`, FastAPI, Pydantic v2 | Pinned, not 3.15 — wheel coverage (ADR 0002). SSE for run progress |
| Database | SQLite (WAL) → Postgres + pgvector | Alembic migrations |
| Fetching | `httpx` (async), `feedparser`; YouTube via Data API v3 (channel RSS was dropped) | Reddit and X come after Phase 0 |
| Transcripts | `youtube-transcript-api`, fallback `yt-dlp` subtitles or Whisper | Unofficial route can break; keep a fallback |
| Text extraction | `trafilatura` (web), PyMuPDF or Docling/Marker (PDF) | Full text for papers, not just abstracts |
| Paper metadata | Semantic Scholar API | Citation count and velocity |
| Embeddings | Small local model via `sentence-transformers` | Phase 2 |
| Clustering | URL / arXiv-ID match, then embedding similarity (HDBSCAN or thresholded agglomerative) | Produces Entities |
| Ranking | Hand-tuned weights → scikit-learn logistic regression | LightGBM only if data warrants |
| LLM | Anthropic SDK behind a thin gateway (or LiteLLM) | Structured outputs, prompt caching, Batch API, per-run budget |
| Tracing / evals | Langfuse, pytest + custom harness, golden set as JSONL | Prompts versioned as files in the repo |
| Spaced repetition | `py-fsrs` | Phase 3 |
| Frontend | Vanilla HTML + CSS + ES modules in `web/`, served as static files by FastAPI (ADR 0003). Revisit a framework only if Phase 3 UI complexity demands it | No Node toolchain, no build step, no CORS or dev proxy |
| Graph viz | Cytoscape.js or react-force-graph | Phase 4 |
| Generated HTML | Sandboxed `<iframe srcdoc>` with strict `sandbox` and CSP | Never inject LLM-generated HTML into the app page |
| Playground | Pyodide or marimo (WASM) | In-browser Python, no server-side execution |
| Video (late) | ffmpeg + local or cloud TTS, Remotion or Manim | Build narrated slides first |
| Deploy | Docker Compose locally; later Fly.io, Railway, or Render | On-demand run, so no scheduler |

---

## 8. Data model

| Table | Purpose and key columns | Phase |
|---|---|---|
| `items` | Unique `(source, external_id)`, canonical URL, title, author, published_at, fetched_at, snippet, lane, raw JSON | 0 |
| `item_metrics` | Append-only snapshots: `item_id`, `captured_at`, metrics JSON | 0 |
| `runs` | `id`, started_at, finished_at, status, trigger | 0 |
| `run_sources` | `run_id`, source, status, items_new, items_updated, duration_ms, error, quota_used | 0 |
| `source_cursors` | source, key, value, updated_at | 0 |
| `events` | ts, item_id, type, `run_id`, `rank_position`, `ranker_version` | 0 |
| `llm_calls` | model, tokens in/out, cost, latency, run_id, stage, prompt_version | 2 |
| `entities`, `entity_items` | Clusters of items | 2 |
| `persona_versions` | Versioned persona (structured + prose) | 2 |
| `notes` | Markdown note per entity, backlinks | 3 |
| `cards` | Flashcard content and SRS state | 3 |
| `concepts`, `entity_concepts`, `concept_edges` | Concept graph | 4 |
| `artifacts` | Generated visuals with the prompt version that produced them | 4 |

---

## 9. Fetching strategy

- **Two lanes.** *Pinned* (chosen feeds, channels, arXiv categories) is always pulled, new since the cursor. *Discovery* is "top of the source": HN front page, HF Daily Papers, later Reddit hot and X search.
- **Incremental runs.** One cursor per source, so each click only processes what is new.
- **Snapshot engagement over time.** Re-fetch metrics for items under ~48h old and append a row each time. Growth rate is a stronger signal than a raw total and cannot be computed later if history is not stored.
- **Canonicalize URLs.** Strip tracking parameters, resolve redirects, normalize arXiv IDs. Cross-source matching depends on this.
- **Be a polite client.** User-Agent with a contact email, one request queue per source, per-source cache TTLs, ETag / `If-Modified-Since`, retries that honor `Retry-After`. Treat quota as a budget.
- **Fail partially.** One broken source never fails the run. Log per-source status and latency, and flag a source unhealthy after repeated failures.

### 9.1 Source details

| Source | How to fetch | Native "top" signal | Notes |
|---|---|---|---|
| Hacker News (`hackernews`; `hacker_news` in code) | Algolia `search_by_date` with `tags=story`, per target or discovery query; no key | points, comments (not stored yet) | Easiest; built first |
| HF Daily Papers (`hf_papers`) | Public endpoint, no auth | upvotes | Deferred to Phase 1; not a documented API, so isolate it and keep fixture tests |
| arXiv (`arxiv`) | Atom API, one query for cs.AI + cs.CL + cs.LG, newest first | none (recency only) | 1 request / 3 s, single connection, 30,000-result cap per query; 429s reported even within limits, so cache and honor `Retry-After` |
| Substack / RSS (`rss`) | Per-publication `/feed` | none (recency only) | Pinned list supplied by me |
| YouTube (`youtube`) | Data API v3 (built): uploads playlist for channel targets; `search.list` for budgeted concept searches; batched `videos.list` for display stats | views, likes, comments (display only) | Needs `YOUTUBE_API_KEY`. Channel RSS was dropped. `search.list` costs 100 units, so it is limited to a few searches per run (ADR 0016) |
| Reddit | Official API, OAuth | score, comments | After Phase 0; recheck current terms and limits |
| X | Official API (pay-per-use) or a third-party reader | likes, reposts, views | Optional, last; about $0.005 per post read |

---

## 10. Ranking strategy

Built in stages. Weights live in a versioned config file (`backend/config/ranking.yaml`) so every change is traceable.

### 10.1 Non-LLM ranking (Phase 1)
1. **Stage A: normalize within each source.** Convert each item's native metric to a *percentile within that source's rolling 7-day window*. Percentiles handle heavy-tailed data better than raw z-scores. Merge sources with a trust weight, then apply recency decay with a per-source half-life (HN in hours, arXiv in days).
2. **Stage B: velocity.** Use growth from the metric snapshots. For HN, the commonly cited front-page formula is roughly points divided by (age + 2) raised to a gravity exponent; treat that as a starting shape and tune against my own labels.
3. **Stage C: cross-source and trust signals.** Boost items that appear in more than one source (by canonical URL or arXiv ID), items from pinned authors or orgs, and items matching keyword allow/deny lists. Penalize items that already appeared in the previous digest.
4. **Stage D: learn from me.** Start with TF-IDF similarity to items I liked, then an embedding classifier on likes and dislikes (the content-only approach Scholar Inbox uses).
5. **Diversity rules.** Cap any one source at about 40% of the top 20, drop near-duplicates, and reserve a couple of slots for exploration.

### 10.2 LLM-assisted ranking (Phase 2)
- Cheap model triage on everything (relevance, topic tags, one-line summary).
- A stronger-model judge on the top slice only: relevance, novelty, practicality against the persona.
- Feature values for every ranked item are logged, so weights can be fit from feedback (logistic regression or a bandit).

### 10.3 Persona
- Structured block (interests with weights, mastered concepts, topics to avoid) plus a short prose summary.
- Regenerated weekly from the event log, versioned, with a diff shown for approval before it replaces the current version.
- From Phase 3, mastery data lowers the score of what I already know and raises gaps.

### 10.4 Evaluating rankers
- Label what I open or rate; log position and ranker version with each event.
- Replay ranking variants offline against stored raw data and snapshots.
- Metrics: NDCG@10, precision@10, and how far down the list the first useful item sits.
- A weight or prompt change ships only if these improve.

---

## 11. LLM layer

| Stage | Model tier | Input | Output |
|---|---|---|---|
| Triage | Cheapest (Haiku-class) | title + snippet for every item | relevance, tags, one-line summary (Pydantic schema) |
| Judge | Cheap or mid | top ~60 entities with more text | relevance, novelty, practicality vs persona |
| Summaries | Mid (Sonnet-class) | full text of top ~15 | tiered summaries with source-span citations |
| Digest | Mid | summaries of top entities | "what changed" digest |
| Deep dive | Mid | one entity | bounded multi-step research with perspective-based questions |
| Visuals | Mid | one entity | SVG / HTML explainer, generated lazily and cached |

**Gateway rules**
- Every call goes through one gateway that writes a row to `llm_calls`.
- Per-run token budget that hard-stops the run when hit.
- Prompt caching for persona and system prompts, Batch API for non-urgent work.
- Prompts live as versioned files in the repo.
- Pre-filter (dedupe, cluster, cheap score) before the LLM so the model only sees a shortlist.

---

## 12. Evals and quality harness

- **Golden set:** my own labels as JSONL, seeded in Phase 0 and 1 (aim for 100+ labeled items early).
- **Ranking evals:** NDCG@10 and precision@10 against my labels, run before any weight change.
- **Summary faithfulness:** does every claim trace to a source span?
- **Cost per useful item:** total spend divided by items I actually opened or saved.
- **Regression run** before any prompt or ranking change ships.
- **Tracing:** Langfuse (or similar) so I can see why an item ranked where it did.
- **A/B by day:** compare a new ranker's feed against the previous one.

---

## 13. Roadmap

Timings assume 8-10 hours a week.

### Phase 0 — Fetch and display, no LLM (~5 days)
Integrate four sources (Hacker News, arXiv, RSS/Substack, and YouTube through the Data API, which needs a key), fetch top items, store raw payloads and metrics, show them on a web page, and log feedback. **No LLM.** Full detail in [`phase-0.md`](phase-0.md).

**Exit:** one click gives a readable multi-source page, broken sources fail visibly, and feedback is logged with position and ranker version.

### Phase 1 — Snapshots and non-LLM ranking (~1-2 weeks)
1. Scheduled metric re-fetch for recent items; `item_metrics` history.
2. Ranking stages A and B with `backend/config/ranking.yaml` and per-source decay.
3. Label items; build the offline replay and eval harness (NDCG@10, precision@10).
4. Stage C (cross-source, trust, keyword lists, previous-digest penalty).
5. Stage D (TF-IDF, then embedding classifier on my labels); diversity rules.
6. Add HF Daily Papers, Reddit, and GitHub releases as adapters.

**Exit:** the new ranker beats the Phase 0 sort on my own NDCG, and I can see why any item ranked where it did.

### Phase 2 — LLM layer and Entities (2-3 weeks)
1. LLM gateway with budget, caching, and `llm_calls` logging.
2. Triage with a Haiku-class model; LLM judge on the top slice.
3. Move to Postgres + pgvector; local embeddings; cluster Items into Entities.
4. Tiered summaries with source-span citations; daily digest.
5. Persona generation (structured + prose), versioning, diff approval.
6. Faithfulness evals; tracing; prompts as versioned files.

**Exit:** LLM features measurably improve ranking or reading time over the non-LLM baseline, at a known cost per run.

### Phase 3 — Grasp layer (~3 weeks)
1. Tiered entity pages and markdown notes with backlinks (and export).
2. "Combine" action to merge notes into a synthesized note.
3. Flashcards and quizzes scheduled with FSRS.
4. Explain-it-back grader.
5. Per-concept mastery tracking; mastery penalty in ranking.
6. Daily HTML report feeding persona updates.
7. "Research further" deep-dive loop with a hard token cap.
8. Streaks and a basic mastery view.

**Exit:** quiz and note data measurably change tomorrow's ranking.

### Phase 4 — Depth (ongoing, pick by interest)
1. Concept graph and correlation matrix; "connects to what you read last week".
2. Visualization tiers: SVG, interactive HTML, narrated slides, then video.
3. Playground: in-browser notebooks and build-a-demo challenges.
4. X adapter, if the cost is worth it, with a credit spend limit set first.
5. Hardening and deployment: Docker Compose to a host, backups, budget alerts.

### Cross-cutting habits
- Log cost and tokens per stage from day one.
- Version prompts, personas, and ranking weights.
- Re-run evals before changing anything that affects ranking or summaries.
- Cut scope rather than building layers at half depth.

---

## 14. Cost estimate

Prices checked Nov 2026; recheck before relying on them.

### 14.1 Unit prices
- **Haiku 5.5:** $0.10 per million input tokens and $0.50 per million output tokens for prompts up to 100K tokens ($0.50 / $2.50 above that, so keep prompts under the cliff).
- **Sonnet 5.5:** $2 input / $10 output per million tokens; Batch API $1 / $5; cache reads $0.10 per million.
- **X API:** pay-per-use, about $0.005 per post read and $0.01 per user read; no free tier for new developers; the same resource requested twice within 24 hours is charged once.
- **YouTube Data API:** free, capped at 10,000 quota units per day.
- **arXiv, Substack RSS, Hacker News:** free.
- **Reddit:** free tier exists; recheck current terms.

### 14.2 Per daily run (about 300 items fetched, ~60 judged, ~15 summarized)

| Stage | Model | Approx. cost |
|---|---|---|
| Triage | Haiku 5.5 | ~$0.06 |
| Judge, top ~60 | Haiku → Sonnet | $0.03 → $0.60 |
| Summaries, top ~15 | Haiku → Sonnet | $0.05 → $0.50 |
| Digest | Sonnet | ~$0.08 |
| Embeddings | Local model | $0 |
| **Per run** | | **~$0.20 (Haiku-heavy) to ~$1.25 (Sonnet-heavy)** |

### 14.3 On-demand extras (per use)
- HTML/SVG visualization: ~$0.10
- "Research further" deep dive: $0.30-1.00
- Flashcards or quiz from a note: ~$0.02
- Narrated slides: ~$0.10 plus TTS
- Real video: highly variable; do not budget until a tool is chosen

### 14.4 Monthly totals (USD, with ~₹90/$ for rough INR)

| Scenario | What's in it | Monthly |
|---|---|---|
| Lean | No X, Haiku-heavy, run locally, light extras | $5-10 (~₹450-900) |
| Realistic | No X, Haiku triage + Sonnet judge/summaries, ~25 runs/month, regular extras | $20-35 (~₹1,800-3,200) |
| Full | Sonnet-heavy runs, X official API for ~30 pinned accounts (~$30-45/month), more extras | $75-100 (~₹6,800-9,000) |

**Hosting:** $0 locally; free tiers or a small VPS (~$5-10/month) if deployed. **Phase 0 itself costs nothing in LLM spend.**

### 14.5 Cost levers
- Haiku for everything high-volume; Sonnet only for the judge's top slice and the digest.
- Batch API for non-urgent work; prompt caching for persona and system prompts.
- Per-run token budget that hard-stops the run.
- Pre-filter before the LLM (dedupe, cluster, cheap score).
- For X: small credit balance with a spend limit set up front.

---

## 15. Prior art and references

### 15.1 Open-source projects (read their code before building the matching piece)
- **Auto-News** (`finaldie/auto-news`): personal aggregator pulling tweets, RSS, YouTube, web articles, Reddit, and journal notes with an LLM to cut noise. Uses one operator class per source with a shared pull/dedup/summarize/publish contract. MIT licensed.
- **Horizon** (`Thysrael/Horizon`): self-hosted Python pipeline that scores items with LLM profiles, dedupes repeated stories, and generates a ranked daily briefing. Look at profile-based scoring.
- **CondenseIt** (`wildlifechorus/condenseit`): summarizes with a local LLM (Ollama) or OpenRouter and learns preferences from star ratings and engagement signals.
- **ai-feeds** (`alienz-dev/ai-feeds`): collects from arXiv, Hugging Face, HN, Reddit, GitHub Trending; LLM relevance scoring against learning interests; SQLite as source of truth. Nearly a Phase 0-2 blueprint.
- **ARA / ai-research-arm:** agents read X, RSS, HN, Reddit, Bluesky, arXiv, and YouTube, then publish a daily digest, a self-updating LLM wiki, model-release timelines, and cited deep dives, orchestrated by GitHub Actions.
- **tech-news-digest:** quality scoring, title-similarity dedup, a penalty for items in the previous digest, and per-source health tracking.

### 15.2 Papers
- **Scholar Inbox: Personalized Paper Recommendations for Scientists** (Flicke et al., ACL 2025 demo; arXiv:2504.08385). Per-user recommender trained on ratings from paper content, a map of science plus active learning for cold start, and a public dataset of ~800k ratings. Closest academic match to the ranking layer.
- **arXivDigest: A Living Lab for Personalized Scientific Literature Recommendation** (Gingstad, Jekteberg, Balog, 2020). Useful for explainable recommendations ("why was this ranked here").
- **Assisting in Writing Wikipedia-like Articles From Scratch with LLMs (STORM)** (Shao et al., arXiv:2402.14207; code at `stanford-oval/storm`). Perspective-guided question asking for grounded research. Borrow for the "research further" loop.

### 15.3 From memory (verify before relying on them)
- Karpathy's `arxiv-sanity-lite` (per-user classifier over paper text, very small codebase).
- smol.ai's AINews newsletter (a bar for what a daily digest should read like).
- FSRS algorithm (open-spaced-repetition project).
- BERTopic for topic clustering; Microsoft GraphRAG for the concept-graph idea.
- MT-Bench / LLM-as-a-judge paper (Zheng et al., 2023) for judge reliability and bias.

I have not audited the code quality of the repos above; skim before copying patterns. Suggested reading order: ai-feeds and Auto-News for structure, Scholar Inbox for ranking design.

---

## 16. Risks

| Risk | Mitigation |
|---|---|
| Scope creep (this is really three products) | Build a thin vertical slice first; exit each phase on its criteria; cut scope rather than half-building layers |
| arXiv 429s despite staying under the limit | Shared queue, caching, honor `Retry-After`, fetch less often |
| YouTube quota exhaustion | Uploads playlists and batched `videos.list`; avoid `search.list`; enforce a daily quota budget |
| Source endpoint changes (HF Daily Papers, transcripts) | Isolate in one adapter; fixture tests; source-health flag; keep fallbacks |
| X cost and terms | Optional and last; spend limit on credits; pluggable adapter |
| Hallucinated summaries | Source-span citations on every claim; faithfulness evals |
| Filter bubble | Exploration slots; diversity rules; mastery-aware ranking |
| LLM cost surprises | Per-run budget, cost logged per stage, cheap-model-first |
| Unsafe generated HTML | Sandboxed iframe with CSP; never inject into the app page |
| Learning from position-biased clicks | Log rank position and ranker version; evaluate offline |

---

## 17. Decisions

### Decided
- **Name:** Grey Cell Fodder (British spelling), tagline "Feed for the little grey cells", repo `grey-cell-fodder`, short alias `greycell`.
- **Top-level layout:** `docs`, `backend`, `web`, `.env`, `README`.
- **Build order:** Phase 0 → 1 → 2 as written, not a compressed spine.
- **Runtime:** Python 3.12 pinned via `uv`; flat module layout in `backend/` ([ADR 0002](decisions/0002-python-and-layout.md)).
- **Frontend:** vanilla HTML/CSS/JS served by FastAPI; no Node, no build step, no CORS ([ADR 0003](decisions/0003-vanilla-web.md)).
- **Phase 0 sources:** `hackernews`, `arxiv`, `rss`, `youtube` (Data API, not channel RSS); HF Daily Papers deferred to Phase 1.
- **Phase 0 has no LLM layer;** ranking strategy comes after the fetch layer works.
- **Source naming:** code keys are `hacker_news`, `arxiv`, `substack`, `youtube`, and `hf_papers` when it lands. This replaces `hackernews` and `rss` (ADR 0020).

### Still open
- **X:** pay for official API access, use a third-party reader, or skip at first.
- **Persona format:** structured weights plus prose, or prose only.
- **Entity as the unit of storage from the start of Phase 2** (leaning yes).
- **Single-user only** (leaning yes) or multi-user later.
- **Pinned lists:** which Substacks and YouTube channels go in the first config (`backend/config/sources.json`, now in use).
- **Embedding model** and **clustering threshold** (decide in Phase 2 from my own data).
- **Hosting:** local only, or deploy after Phase 3.

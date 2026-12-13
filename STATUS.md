# Status

**Phase:** 0 — Fetch and display with intent lanes and an optional free judge (ADR 0023)
**Last updated:** 13 Dec 2026

## Done

- [x] Decisions locked: build order A, flat backend layout, Python 3.12 + uv, vanilla
      HTML/CSS/JS served by FastAPI, four Phase 0 sources (HF deferred)
- [x] Repo foundation: git, uv, justfile, CI, pre-commit, AGENTS.md, ADRs
- [x] Folder skeleton and a runnable FastAPI app that serves `web/`
- [x] On-demand refresh prototype for YouTube, arXiv, Substack, and Hacker News
- [x] Manage sources panel with provider and target switches, session targets, and browser-saved targets
- [x] One provider limit for saved and discovered items, with saved-target coverage where slots allow
- [x] Opt-in discovery across Hacker News, arXiv, YouTube, and public Substack searches
- [x] Monochrome reading layout with Feed, Saved, Settings, and Run history, ambient neural animation, and muted accents
- [x] Domain selector and Sources settings for domain-specific targets, limits, and discovery
- [x] Substack target entry accepts profile links, publication slugs, and custom-domain URLs
- [x] Providers for people you follow ship without targets. Add and keep those in Sources
- [x] Successful feed runs persist per domain in SQLite with their original item order and details
- [x] Domain source settings persist in SQLite with a one-time import from browser storage
- [x] Bookmark icons toggle Saved items, with distinct open, save, and unsave feedback per domain
- [x] One Topics list per domain drives every provider's discovery and the judge; Concepts and Discovery tabs are merged (ADR 0025)
- [x] YouTube concept searches default to Relevance, with an optional Most viewed order per concept
- [x] YouTube discovery slots follow the search result order and live cards show raw YouTube counts
- [x] AI Engineering starts with Context Engineering, Harness Engineering, and LLM Releases
- [x] YouTube Discover reserves a 30/70 split for selected channels and discovery, with backfill
- [x] Topic editor uses a dedicated dialog with description, related terms, YouTube phrases, and an optional arXiv query
- [x] Private GitHub repository configured as the project remote
- [x] Docs reconciled with the decisions above (11 Dec 2026 pass: ADR status lines, source notes, layout, and `docs/phase-0.md` §0 deviations)
- [x] Config-driven intent lanes per domain (What's new, Learn, Research, Articles for AI Engineering), each with its own freshness, maximum age, and followed/discovery split (ADR 0021)
- [x] Quality gates: anchor and negative terms, hype patterns, Hacker News points floor, YouTube Shorts and stats before ranking, and no repeats of opened, saved, rated, or stale items
- [x] Every feed item shows why it was chosen; thumbs up and down with a reason are stored per run, position, and lane
- [x] Curated source pools with no key: Hugging Face Daily Papers, lab and expert blog feeds, and GitHub releases for vLLM, Transformers, and MCP. Each target can be switched off in Settings (ADR 0022)
- [x] Free LLM judge: OpenRouter `:free` models read the likeliest items (transcripts, full text, channel standing, Hacker News threads) and rate fit, depth, substance, hype, and vendor pitch. Ten items per request, cached once per item, at most 6 requests a run and 40 a day (ADR 0023)
- [x] Settings → Usage: live OpenRouter and Tavily usage, the judge's daily budget, and an estimated YouTube quota, each with its reset time (ADR 0024)
- [x] Persona file per domain (`backend/data/persona/<domain>.md`): stated preferences plus a summary of your activity rebuilt every run. The judge reads it. Settings → Persona edits the stated part and shows the summary
- [x] The feed header warns when the judge budget or the free OpenRouter quota runs low
- [x] YouTube selection judges every candidate on engagement (no early cut). Learn scores total views and like ratio instead of views per day. Shorts and videos under a minute are dropped
- [x] Compact briefing screen: lane switcher with a purpose line per lane, a followed or discovered badge, labeled Useful, Skip, and Save actions, collapsed skipped items, and provider filters under "Sources & details"
- [x] Lanes are defined by format, not source; ratings, saves, and opens now move source and topic scores; repeats count days shown, not runs; judged releases and news always go to What's new (ADR 0026)
- [x] Persona activity lists each item once, starts with patterns learned from your ratings, and always fits what the judge reads (ADR 0027)
- [x] Discoveries need judge fit 3 and are dropped when intro level and thin (ADR 0028).
      The early video exception was retired by ADR 0033.
- [x] Healthy feeds survive failed targets and searches. Both POST routes report live source
      counts and safe errors. The feed shows partial results and keeps the previous run on
      empty or failed attempts ([ADR 0029](docs/decisions/0029-partial-runs.md)).
- [x] Judge replies must identify a unique item in their batch. Both run routes reject
      overlapping requests with HTTP 409. Persona edits are atomic, reserved headings are
      rejected, and the judge sees every enabled topic name with API-sized preferences
      ([ADR 0030](docs/decisions/0030-run-and-judgment-integrity.md)).
- [x] Ranker `lanes-v3` uses points per day in rate lanes, matches hyphenated terms,
      preserves configured candidate pools, and shares repeat history and new-item badges
      across arXiv and HF paper versions ([ADR 0031](docs/decisions/0031-ranking-inputs.md)).

- [x] Clear history preserves exposure days. Settings → Storage resets recommendation
      memory per domain without clearing runs, ratings or bookmarks. Schema 8 backfills
      available runs ([ADR 0032](docs/decisions/0032-recommendation-memory.md)).
- [x] Ranker `lanes-v4` keeps current bookmarks out after reset without restoring old
      preference signals. AI Engineering requires 500 verified YouTube views for every
      channel and archives the selection count ([ADR 0033](docs/decisions/0033-recommendation-gates.md)).
- [x] Short, calm motion: cards arrive on a new run, lane or filter, skipped items ease closed,
      Useful and Save pop, views and Settings tabs fade, and Run breathes while running. Off under
      reduced motion; repaints do not replay it (`web/js/motion.js`)
- [x] Visual pass: softer surfaces, frosted navigation, sliding segmented lanes and Settings tabs,
      theme crossfade, usage rings. Same palette
- [x] Run history is now Activity (Runs and Usage). Clear history and Reset memory sit under the
      runs. Settings keeps Sources, Topics and Persona.
      Sources groups arXiv with HF Papers (Papers) and Substack with Blogs (Articles)
- [x] From 1500px wide the layout grows to 1240px, with slightly larger item text
- [x] A memory reset also hides earlier ratings and read marks ([ADR 0034](docs/decisions/0034-reset-clears-what-you-see.md))
- [x] Lanes are a grid of equal cards, each with its source's logo (`web/logos/`)

## Next (in order)

1. Use the feed for a week and rate items. Build a deterministic candidate fixture before
   tuning weights, anchors or thresholds. Evaluate ranking changes against ratings with
   NDCG@10, precision@10 and label coverage.
2. Review the remaining [13 Dec findings](docs/code-review-2026-12-13.md), including historical
   judgments, filtered positions and the time budget for judging.
3. Decide which remaining gaps in `docs/phase-0.md` §0 to build or defer, including live SSE
   progress, a contact User-Agent, HTTP retries and ETag cache, raw payloads and metric snapshots.

## Open decisions

- **Source keys.** Decided: code keys `hacker_news`, `arxiv`, `substack`, `youtube` (ADR 0020).
- **Adapter contract.** Code uses async `fetch_<source>(target, client)` functions with no
  cursors. AGENTS.md and the plan describe a `SourceAdapter` with cursors. Keep the plan, or
  record the function form as the contract.
- **Event context (recommended).** Add `events.context` JSON (`sort`, `source_filter`,
  `page_size`) plus `session_id` and `client_ts`. Without it, position-based labels are
  ambiguous and dwell time can never be computed later. Current feedback rows store the
  surface and source filter but not the rest.
- **Metric snapshots (recommended).** Add `metrics_hash` and append only when metrics change;
  otherwise `item_metrics` grows thousands of duplicate rows and velocity gets noisy.
- **Raw payload history (recommended).** Append-only `raw_payloads` table so payload history
  survives adapter changes; `items.raw` alone keeps only the latest copy.
- **Run reproducibility (recommended).** `runs.config_hash` and `runs.ranker_version`. Current
  runs store `lanes-v4` as their ranker version but no config hash or full candidate pool.

## Notes

- The working prototype serves `backend.main:app` from the repo root. The `just` recipes
  use Python 3.12 with `requirements.txt` and `requirements-dev.txt`.
- The working YouTube adapter uses `YOUTUBE_API_KEY` and the Data API. Channel RSS is the
  original Phase 0 plan and is no longer used. See `docs/sources/youtube.md`.
- YouTube concept searches supply candidates; the search order is one input to relevance. Stats
  and duration are fetched for every candidate before ranking and omitted from stored runs and
  bookmarks. See ADRs 0018 and 0021.
- alphaXiv is not added: it has no public feed, only an MCP server that needs an API key from you. See ADR 0022.
- Lanes, gates, and thresholds are config in `backend/config/domains.json`. Another domain
  defines its own lanes and terms there. See ADR 0021.
- Public Substack discovery uses `TAVILY_SEARCH_ENABLED` and `TAVILY_API_KEY`. See ADR 0015.
- Backend defaults live in `backend/config/sources.json`. See ADR 0013 for persistent source settings.
- `backend/config/domains.json` defines each domain's default targets, topics, lanes, and quality gates. Discovery queries are derived from topics (ADR 0025).
- Run history, source settings, saved items, and feedback use `backend/data/feed.sqlite3`.
  Set `GCF_DB_PATH` to override it.
- Estimated effort for Phase 0 is ~5 focused days, but 1–2 weeks part-time is realistic.

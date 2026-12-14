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
- [x] Monochrome reading layout with Feed, Saved, Settings, and Run history, and muted accents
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
- [x] Slop is a distinct skip reason and lowers affinity for the source, like clickbait or hype
- [x] Curated source pools with no key: Hugging Face Daily Papers, lab and expert blog feeds, and GitHub releases for vLLM, Transformers, and MCP. Each target can be switched off in Settings (ADR 0022)
- [x] Free LLM judge: OpenRouter `:free` models read the likeliest items (transcripts, full text, channel standing, Hacker News threads) and rate fit, depth, substance, hype, and vendor pitch. Twenty items per request (ADR 0037), cached once per item, at most 12 requests a run, and no more a day than OpenRouter's free limit for the key (ADR 0023, ADR 0038)
- [x] Activity → Usage shows one OpenRouter free quota card with this app's failed attempts,
      plus Tavily usage and estimated YouTube quota (ADR 0024). The judge reads OpenRouter's
      remaining count before each run and spends no more; `LLM_DAILY_REQUESTS` is an optional
      extra cap ([ADR 0038](docs/decisions/0038-openrouter-sets-the-daily-budget.md))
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
      Useful and Save pop, views and Settings tabs fade, and Run dims and shows a small spinner while running. Off under
      reduced motion; repaints do not replay it (`web/js/motion.js`)
- [x] Consistency pass: one page width on every view, one control height, company logos in
      Settings, Saved as cards, a sidebar rail from 761 to 1023px and a tighter phone header.
      The look is recorded in `PRODUCT.md` and `DESIGN.md`
- [x] Visual pass: softer surfaces, frosted navigation, sliding segmented lanes and Settings tabs,
      theme crossfade, usage rings. Same palette
- [x] Run history is now Activity (Runs and Usage). Clear history and Reset memory sit under the
      runs. Settings keeps Sources, Topics and Persona.
- [x] Activity and Settings tabs, feed lanes, source filters and past runs have their own URLs.
      Reload and browser Back/Forward restore the selection, including Activity → Usage.
- [x] Startup waits for navigation to select a view before displaying it or highlighting
      its sidebar link, preventing a flash of Today’s feed on other pages.
      Sources groups arXiv with HF Papers (Papers) and Substack with Blogs (Articles)
- [x] Briefing and feed lanes fit up to three cards per row, falling back to two or one
      as space shrinks. Long titles wrap under video thumbnails.
- [x] IBM Plex Sans throughout, with 34px page headings, 18px card titles, 14px descriptions
      and 12px metadata at the default browser font size.
- [x] Skip confirmations fade after five seconds below the grid. Focusing Show pauses
      dismissal. Show restores the card without changing its rating. Reloads and tab changes
      keep skipped cards hidden.
- [x] Cards show the target beside the source at the top, full-color thumbnails in both themes,
      and the published time beside the Useful, Skip, and Save icons.
- [x] RSS and Atom feeds, HF Papers, and discovered Substack posts use covers from existing
      responses. Cards load images lazily and fall back to text if an image fails.
- [x] A memory reset also hides earlier ratings and read marks ([ADR 0034](docs/decisions/0034-reset-clears-what-you-see.md))
- [x] Lanes are a grid of equal cards, each with its source's logo (`web/logos/`)
- [x] The feed opens on a Briefing: the top item per lane, new items by topic, and releases
- [x] Each run records a funnel (found, removed, judged, cut, shown), shown in Activity, and saves
      its full candidate pool for offline replay. Schema 9 ([ADR 0035](docs/decisions/0035-quality-bar-feed-size.md))
- [x] Ranker `lanes-v5`: a quality bar on the judge's fit, flexible lanes, one feed-size setting
      (about 20, 40 or 60), More / Normal / Less per source instead of item limits, and unread items
      without topic words sent to the judge (ADR 0035)
- [x] Launch posts (judged release or news) skip the thin-intro gate. Eugene Yan, Hamel
      Husain and four Anthropic feeds join the curated blogs, and Latent Space is followed again ([ADR 0036](docs/decisions/0036-launch-posts-and-more-sources.md))
- [x] While the judge is on, items that miss the anchor terms wait for a reading instead of
      being dropped unread, and the judge reads 20 items a request ([ADR 0037](docs/decisions/0037-judge-reads-anchor-misses.md))

- [x] Activity → Runs shows one card per run, grouped by day, with shown, new and found counts,
      the lane split, and "How it was picked" inside the card (`web/js/runs.js`)
- [x] While a run is going, the Run button dims and a thin spinner turns beside "Running"; nothing else is added to the page.
      The "Run complete." banner is gone; partial results and failures still show
- [x] The lane tab line has search, one logo filter per source and sorting (recommended, newest,
      judge rating, title). In Briefing any of them lists matches from every lane
      (`web/js/toolbar.js`). Source points are not archived, so there is no points sort

## Next (in order)

1. Run `lanes-v5` for a few days, read the funnels, and rate items. Then score it against `lanes-v4`
   on the saved candidate pools with NDCG@10 and precision@10.
2. Use the feed for a week and rate items. Build a deterministic candidate fixture before
   tuning weights, anchors or thresholds. Evaluate ranking changes against ratings with
   NDCG@10, precision@10 and label coverage.
3. Review the remaining [13 Dec findings](docs/code-review-2026-12-13.md), including historical
   judgments, filtered positions and the time budget for judging.
4. Decide which remaining gaps in `docs/phase-0.md` §0 to build or defer, including live SSE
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
- **Run reproducibility (recommended).** `runs.config_hash`. Runs store their ranker version, and
  `backend/data/candidate-pools/` keeps each run's full candidate pool (ADR 0035).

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

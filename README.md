# Grey Cell Fodder

*Feed for the little grey cells.*

A personal, run-on-demand feed for people who want to keep up with a technical field without
doomscrolling it. You click **Run**, it pulls from sources you chose plus a few it discovers,
throws out the noise, and shows a short briefing sorted by what you came for: what changed, what
to learn, what to read.

It starts with one domain, **AI engineering**, and is built so another domain (say, culture) is a
config change, not a rewrite.

> **Status:** early and single-user. It runs on your machine, on demand: no accounts, no
> background crawling, no hosted service. See [`STATUS.md`](STATUS.md) for the live state.

## Why it exists

Most feeds rank by popularity and keywords, so "AI agents" matches everything that mentions the
words. This project tries to rank by *fit for you*:

- **Lanes, not a pile.** Each domain defines intent lanes. AI Engineering has **What's new**,
  **Learn**, **Research**, and **Articles**, each with its own freshness window, scoring weights,
  and share for authors you follow versus discoveries.
- **Quality gates before ranking.** Clickbait and hype patterns, off-topic items, very short
  videos, thin or already-seen items, and low-engagement discoveries are dropped.
- **Trust tiers.** People you follow, curated pools (lab blogs, release notes, community-voted
  papers), and open discovery are labeled differently and held to different bars.
- **An optional LLM judge on free models only.** It reads the likeliest items and rates fit,
  depth, substance, hype, and vendor pitch, then writes a one-line "why read this".
- **A persona you can read and edit.** A markdown file holds what you want, your topics, and a
  summary of what you actually open, save, and skip. The judge reads it.
- **Every item says why it is there**, for example "You follow AI Engineer" or "Discovery ·
  Harness Engineering · 54 points on Hacker News".

## Sources

| Source | What it gives | Key needed |
|---|---|---|
| YouTube | Latest uploads from channels you follow, plus topic searches | `YOUTUBE_API_KEY` |
| Substack | Posts from publications you follow; optional public search through Tavily | Tavily key for search only |
| arXiv | Recent papers matching your topics | No |
| Hacker News | Stories matching your topics, with points and comment counts | No |
| Hugging Face Daily Papers | Community-voted papers with summaries | No |
| Blog feeds | Lab and expert blogs (OpenAI, DeepMind, NVIDIA, Hugging Face, and others) | No |
| GitHub releases | Release notes for a few key projects (vLLM, Transformers, MCP) | No |

You add the channels and publications you follow in **Settings → Sources & limits**. The shipped
defaults for those are empty on purpose.

## How a run works

1. **Fetch** from every enabled source, plus topic-driven discovery if switched on.
2. **Merge and de-duplicate** across sources, with no early cut.
3. **Gate** out noise and anything you have already opened, saved, rated, or seen too often.
4. **Gather evidence** for the likeliest items: article text, Hacker News threads, channel
   standing, and YouTube transcripts when available.
5. **Judge** them with a free model, in batches, with every judgment cached. If the LLM is
   unavailable, the heuristics score alone.
6. **Allocate** items into lanes by each lane's weights and followed/discovery split, and show them.

You then mark items **Useful**, **Skip** (with a reason: off-topic, clickbait, seen it, too basic,
too advanced), or **Save**. Those choices are stored and feed back into the persona and the
repeat filter. They do not retrain weights yet.

## Settings

- **Sources & limits:** switch providers and targets on or off, and set item limits.
- **Topics:** your interests in one list. Hacker News, arXiv, YouTube, and Substack searches, the
  keyword checks, and the judge are all derived from it.
- **Persona:** edit how you like things (level, formats, dislikes, who you trust).
- **Usage:** what each service allows, how much is used, and when it resets.
- **Run history:** every run, with the queries and candidates behind it.

## Quickstart

Install [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just). Run these
from the repository root. The recipes use Python 3.12 through uv. It was developed on Windows.

```powershell
just install   # prepare the check environment and install Git hooks
just dev       # http://127.0.0.1:8000
just check     # Ruff lint and formatting, mypy, and offline unit tests
```

Copy `.env.example` to `.env` and add only the keys you want:

- `YOUTUBE_API_KEY` for YouTube (the free Data API quota is enough for daily use).
- `OPENROUTER_KEY` to turn the judge on. Only `:free` models are ever called. The gateway
  refuses others, within a daily request budget of 40 and 6 per run by default.
- `TAVILY_SEARCH_ENABLED=true` and `TAVILY_API_KEY` for public Substack discovery.

With no keys at all, the keyless sources still work. Set `GCF_DB_PATH` to keep the SQLite file
somewhere other than `backend/data/feed.sqlite3`.

## Privacy, cost, and safety

- **Local first.** Runs, ratings, saved items, and settings live in a local SQLite file. Your
  persona is a markdown file next to it. Neither is tracked by git.
- **What leaves your machine.** Requests go to the sources above. When the judge is on, public
  item text and your persona go to OpenRouter. Nothing else.
- **Cost.** Free models and free API tiers. There are no paid calls, and budgets are enforced.
- **Run it on localhost only.** The API has no authentication and spends your API keys' quotas,
  so keep the server bound to `127.0.0.1` (the `just dev` default) and do not expose it.
- **Never commit `.env`.** It is gitignored. Only `.env.example` is tracked.

## Layout

```
backend/          FastAPI app, adapters, and the refresh pipeline
  sources/        one file per source; the only code that knows a source's API
  pipeline/       refresh, ranking, quality gates, lanes, and the LLM judge
  llm/            free-model gateway with fallback and a request budget
  api/            /api/feed/* and /api/usage endpoints
  storage/        SQLite schema, runs, ratings, judgments, persona, usage
  model/          Pydantic models
  config/         provider defaults and domain profiles (lanes, gates, topics)
web/              vanilla HTML, CSS, and ES modules served by the backend; no build step
docs/             plan, decisions (ADRs), and per-source notes
```

Built with Python 3.12, FastAPI, SQLite, Pydantic, and httpx. Tests run offline against mocked
HTTP.

## Adding a domain

A domain is a profile in `backend/config/domains.json`: its default targets, topics, lanes, and
quality gates. The engine is shared. Adding a new *kind* of source is one adapter file under
`backend/sources/`.

## Docs

- [`STATUS.md`](STATUS.md): what is done and what is next
- [`docs/initial-plan.md`](docs/initial-plan.md): the full idea, architecture, and roadmap
- [`docs/phase-0.md`](docs/phase-0.md): the first build plan
- [`docs/decisions/`](docs/decisions/): architecture decision records; they override older prose
- [`docs/sources/`](docs/sources/): endpoints, limits, and quirks per source
- [`AGENTS.md`](AGENTS.md): rules for AI agents working in this repo

## Where it is going

Next: an offline replay that scores ranking changes against your ratings, then per-source
reputation learned from them. Later: notes, flashcards, and quizzes whose results feed back into
what the feed shows. The long version is in the plan.

## License

No license has been chosen yet, so all rights are reserved.

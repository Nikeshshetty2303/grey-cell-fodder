# 0023 — A free LLM judge and a persona file

**Status:** accepted. Lifts the Phase 0 rule against LLM calls.
**Date:** 11 Dec 2026

Views, likes, points, and keywords measure popularity, not substance. The first ratings were
all skips: vendor and enterprise talks, clickbait, and beginner videos that matched our keywords
and had real audiences. Blogs and Substack have no engagement signal at all. Telling a
practitioner piece from marketing needs someone to read it.

## Judge

A free model reads the likeliest candidates and returns, per item: fit (0–5), depth (intro,
practitioner, advanced), substance (0–5), hype (0–5), whether it is a vendor pitch, its format,
and one sentence for the reader. `backend/pipeline/judge.py` holds the rubric.

- **Free only.** The gateway (`backend/llm/gateway.py`) calls OpenRouter and refuses any model
  that is not `:free` or `openrouter/free`. Defaults: Muse Ember, Nemotron 3.5 Super, then
  `openrouter/free`. `LLM_MODELS` overrides the list, and paid entries are dropped.
- **Cheap.** Ten items per request. Every judgment is cached in `item_judgments` under a rubric
  version, so an item is judged once. A run makes at most 6 requests and a day at most 40,
  below the free tier's 50. `LLM_RUN_REQUESTS` and `LLM_DAILY_REQUESTS` change this. Every
  attempt is logged in `llm_calls`, and failed ones count too, since the provider counts them.
- **Bounded.** Judging stops after 75 seconds. Unjudged items keep the heuristic scores and are
  judged on a later run. Without a key, nothing changes.
- **What it reads.** The title, the channel and its subscribers, length, simple substance
  hints (word count, code blocks, paper and repository links), and either a transcript excerpt
  or up to 1,200 characters of text. Only public content and the persona are sent.

## Evidence gathered for the judge

- Full post text from feeds that include it (Substack and most blogs).
- Hacker News threads for shortlisted articles, matched by URL. Their points become the
  article's engagement.
- YouTube channel names and subscriber counts (about 3 quota units a run).
- Transcripts for shortlisted, unjudged videos, through `youtube-transcript-api`. The library
  is unofficial, so a failure only means the judge reads the description instead.

## Ranking

- The shortlist is each lane's top three times its slots, with lanes taking turns, up to 60.
  A second pass judges items that would be shown unread.
- A judgment replaces keyword relevance (`fit / 5`) and adds a quality term,
  `(fit + substance) / 10`, weighted per lane (`weights.quality`).
- A discovery is dropped when the judge rates its fit at 1 or below or its hype at 4 or above,
  or when it is a thin vendor pitch: substance 2 or below and not a release or news item.
  Followed sources are never dropped, only pushed down.
- `depth_penalty` adds noise by depth. AI Engineering penalizes `intro` by 0.4.

## Persona

`backend/data/persona/<domain>.md` is written on every run and is not tracked by git.

- **What I want** is seeded from the profile's `persona` text and is the reader's to edit.
  Edits are kept.
- **Topics I follow** is copied from Settings → Topics (ADR 0025) on every run. It is read-only
  here, so the interests are edited in one place.
- **What my activity shows** is rebuilt from ratings with their reasons, opens, saves, and opens
  per source. It is plain counting, with no LLM call.

The judge receives the first 4,500 characters of the file, so each rating shapes the next
judgments. Settings → Persona shows both sections. "What I want" is editable there (up to 2,000
characters, so the topics and the activity summary keep room), with a button to restore the profile's default.
The same text can be edited in the file. A change applies to items judged afterward, because
cached judgments are not redone.

## Consequences

- The first run judges about 40 items in about 4 requests and adds about 30 seconds. Later runs
  judge only new items.
- Free models are rate-limited upstream and sometimes unavailable. The fallback list and the
  heuristics cover this.
- Judgments are cached by rubric version, not by persona. A big change to the persona needs a
  rubric version bump to rejudge older items.
- Archived runs show the judgment by joining `item_judgments`.

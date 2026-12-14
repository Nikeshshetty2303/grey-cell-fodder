# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One person, the owner: an AI engineer who runs the app locally to keep up and keep learning, at a
practitioner level (working knowledge, real examples, code). No other audience is planned for design
work, so there is no onboarding or account system to design for.

The laptop monitor is the main screen. Phone widths must still work, but come second.

## Product Purpose

A personal, run-on-demand feed and learning tool for AI engineering content. One click fetches from
chosen sources, gates out noise and sorts what is left by intent, so there is something worth reading
within a couple of minutes.

The reader has four jobs: stay current on news and releases, learn concepts, read research relevant
to practice, and read practitioner articles. Success is opening it most mornings, ranking that
improves with feedback, and reading that turns into retained knowledge.

## Positioning

The owner's own sources, topics, persona and feedback shape the feed, nothing is ranked for
engagement, and each item says why it is shown.

## Operating Context

- Runs on the owner's machine at `127.0.0.1`, started by hand. No background crawling.
- Press **Run**, scan the Briefing or a lane (What's new, Learn, Research, Articles), open items,
  and mark them Useful, Skip or Save.
- Activity holds past runs, usage against free quotas, and memory controls. Settings holds sources,
  topics and the persona.

## Capabilities and Constraints

- Sources: YouTube, Substack, arXiv, Hacker News, Hugging Face Daily Papers, lab and expert blogs,
  GitHub releases.
- LLM judging uses free OpenRouter models only, on a daily request budget, with heuristics as the
  fallback. Budget and partial failures have to be visible.
- A run reports no progress, and some sources are rate-limited.
- Vanilla HTML, CSS and ES modules served by the Python backend: no framework, bundler or Node
  toolchain, and no new dependency without asking.
- The API has no authentication and must stay bound to localhost.
- Summaries, notes, flashcards and reports are in the plan but not built.

## Brand Commitments

- Name: Grey Cell Fodder. Tagline: "Feed for the little grey cells."
- A calm, subtle style. The owner has turned down bright, many-coloured effects and large loading
  animations.
- Light and dark themes are both supported.

## Evidence on Hand

- Real run history, ratings and feed items in the local database.
- Source logos in `web/logos/`.
- There are no testimonials, users, pricing or benchmarks. Do not invent any.

## Product Principles

1. Quality over volume: filter hype, off-topic and repeat items before ranking.
2. Organize by what the reader wants to do, not by which provider an item came from.
3. Say why each item is shown.
4. The reader stays in control: nothing runs, spends quota or forgets unless asked.
5. Keep the interface quiet, so the content carries it.

## Accessibility & Inclusion

No formal standard. Keep the basics the app has now: keyboard use, readable contrast in both themes,
reduced motion and screen-reader labels.

# 0025 — One Topics list replaces Concepts and Discovery

**Status:** accepted
**Date:** 11 Dec 2026

## Context

A reader's interests were written down three times. Concepts (ADR 0016) held YouTube search
phrases and related terms. The profile's discovery block held the Hacker News, arXiv, and Tavily
queries and a topic-to-terms map. The quality anchors were a third copy. They split only because
the code did: one list served YouTube and the other served everything else. With the judge and
the persona in place (ADR 0023), the split also hid what each piece does. Topics decide what is
fetched; the persona decides what is good among what was fetched.

## Decision

A domain has one list of **topics**. Each has a name, a one-line description, optional YouTube
search phrases, related terms, an enabled switch, a YouTube search order, and an optional arXiv
query.

- **Searches are derived, not written.** `build_discovery` makes the Hacker News queries (a
  topic's name and its first related term), one Tavily query naming up to three topics, and one
  combined arXiv query over the domain's categories. A topic's own arXiv query replaces its
  derived clause. The old `discovery.queries` and `discovery.topics` in `domains.json` are gone.
  Discovery is rebuilt from the reader's topics on every run.
- **YouTube** searches only topics that have phrases, as in ADR 0016.
- **Anchors** are the profile's base vocabulary plus every topic name and related term, so
  adding a topic widens the keyword checks too.
- **The persona** gains a read-only "Topics I follow" section, copied from the list on every run
  and read by the judge. The seed in `domains.json` now covers taste only: level, formats,
  dislikes, trusted names.
- **Settings** has one Topics tab with the Discover switch, the list, and the editor. Concepts
  and Discovery are gone.

## Migration

Saved preferences keep a `concepts` key until the first save. A read turns them into topics in
memory and appends the profile's topics that have no YouTube phrases (the old Discovery topics),
so a reader who had only the three default concepts does not lose Model Evaluation, AI Agents,
or Model Inference. A concept that shares a profile topic's name borrows its description. A
concept the reader removed from the defaults stays removed. The first save writes `topics` and
drops `concepts`. No schema change: preferences are JSON.

## Consequences

- Interests are edited once. A second domain defines topics and categories and gets its searches
  for free.
- Hacker News searches grew from hand-picked phrases to a topic name and one term each, so they
  are less tuned. Related terms are now what to adjust.
- The run trace still calls the YouTube topic list `concepts`, so older stored runs read the same.
- Persona text grew by the topics section, so the judge now reads up to 4,500 characters.

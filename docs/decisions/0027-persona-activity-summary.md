# 0027 — A shorter, deduplicated persona activity with learned patterns

**Status:** accepted
**Date:** 12 Dec 2026
**Amends:** ADR 0023

## Context

The persona's activity section listed raw titles under Found useful, Saved, Skipped, and Opened
recently. One item could appear three times, opens (a weak signal) filled the most room, and the
file grew past the 4,500 characters the judge reads, so its end was cut. The judge had to infer
patterns from titles alone.

## Decision

- **One line per item**, under its strongest reaction: its latest rating, else a save, else an
  open. Saved items without a rating are marked "(saved)" under Found useful. The Opened
  recently list is gone. Opens appear only as a count per source.
- **Patterns so far** come first: the sources and topics whose learned score (ADR 0026) is at
  least 0.25 either way, and a note when intro or advanced material is often skipped. No LLM
  call: the lines come straight from the scores.
- **The file fits the judge's limit.** What the reader wrote and the topics always fit. Activity
  gets the remaining room, and the oldest examples are dropped first. `PERSONA_CHARS` now
  lives in `model/judgment.py`, shared by the judge and the persona.

## Consequences

- Patterns are only as good as the scores. YouTube channels archived before ADR 0026 have no
  name, so skipped videos from that time do not name a source yet.
- Cached judgments are not redone when the persona changes. Only new items are judged with it.

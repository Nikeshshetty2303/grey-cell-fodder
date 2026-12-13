# 0030 — Protect judge results, request budgets and persona edits

**Accepted 13 Dec 2026.** Amends [ADR 0023](0023-llm-judge-and-persona.md)
and [ADR 0027](0027-persona-activity-summary.md).

## Match replies to batch items

Only a list of item objects can supply judgments. Each ID must match a one-based number
in that batch, either as an integer, a decimal string or a label such as `item 2`.
A repeated ID invalidates all replies for that ID, including the first. Valid siblings
can still be cached. Items without a usable judgment retain heuristic scoring.

The rubric and scale are unchanged. Existing cache entries remain in place. Stored verdicts
lack the original reply IDs, so there is no reliable way to identify past mismatches.

## Allow one active run in the server process

All domains share one judge budget. Both feed POST routes acquire the same nonblocking
guard before planning a run. An overlapping request receives HTTP 409 and can be retried
after the active run finishes. No requests are queued. This also applies when judging is off.

Cancellation drains outstanding judge tasks before logging attempts. Log calls before
writing the judgment cache so a cache failure cannot erase quota usage. Hold the guard
through logging and run storage, and release it on success, error or cancellation.

This fits the single-process deployment in ADR 0001. Multiple workers would need
transactional reservation of attempts. A process crash before logging can still leave
the daily count incomplete.

## Preserve the reader's input

The persona editor rejects all three generated section headings. The server serializes
file updates and replaces the previous file only after a complete write. Settings and the
judge use the same rendering logic. An edit and its returned snapshot are one operation.

Within the 4,500-character limit, preserve the reader's statement and all enabled topic
names. Reserve 300 characters for activity, then include whole topic descriptions and
related terms as space allows. Activity can use any remaining room. If even the patterns
and counts overflow, keep the counts first. The complete topic definitions stay in
preferences. The 2,000-character statement limit applies to edits through the API.
External editors do not participate in the server lock.

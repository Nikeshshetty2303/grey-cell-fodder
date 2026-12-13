# 0029 — Keep results from healthy targets

**Accepted 13 Dec 2026.** Extends [run history](0012-sqlite-run-history.md) and
[YouTube discovery](0016-youtube-concept-retrieval.md).

A failed fetch used to discard results from other feeds. Several discovery paths treated
failures as empty searches. The same outage could therefore look like a failed run or a quiet day.

## Decision

The pipeline records the outcome of each saved target and discovery query before merging
candidates. A successful empty result counts as a response. Expected transport, configuration
and parsing errors exclude only that target. Cancellation still propagates.

Both POST endpoints, `/api/feed/runs` and `/api/feed/refresh`, return a compact JSON object
in `X-Source-Status` when sources run. Each provider has one entry.

| Field | Meaning |
| --- | --- |
| `status` | `ok`, `partial` or `failed` according to how many attempts failed |
| `attempts`, `failed` | Targets and searches attempted, and how many raised a handled error |
| `fetched`, `shown` | Items before deduplication and after final selection |
| `duration_ms` | Elapsed fetch time for that provider, including concurrent searches |
| `error` | A safe category or HTTP status, null on success. Raw messages can include keys. |

The report covers candidate retrieval. Optional details, transcripts, discussions and judging
are outside those counts. One target can make several HTTP requests. The distinction matters
for quota estimates, which continue to use the existing usage log.

If every attempted fetch fails, the API returns HTTP 502 and the report. Otherwise the existing
success bodies are preserved, including the empty-run cases. Only nonempty runs are archived.
The browser shows a warning and details for live results and keeps the previous feed visible
after an empty or failed attempt.

## Consequences

Clients can continue to consume the same success payloads. Reports stay small because their
size follows the number of providers. They are available only in the current page session.
Saving historical source health or individual target diagnostics would require a separate
storage decision. A partial run still becomes the baseline for the next run's new-item badges.

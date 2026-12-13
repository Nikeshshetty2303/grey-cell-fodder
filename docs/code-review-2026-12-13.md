# Grey Cell Fodder code review · 13 December 2026

**Fix the integrity of judgments and feedback before tuning lane weights.** A wrong label
can change what gets dropped, stay in the cache and change what an old run appears to have
shown. The current archive supports reading past feeds. It cannot yet evaluate a change that
would have promoted an unseen candidate.

The review covered source adapters, models and config, ranking, the judge, SQLite, FastAPI,
the web app, tests, CI and design records. Checks used fake providers, temporary databases
and mock judge replies. No real provider availability or ranking quality was measured.

## Fixed in this pass

One timeout among seven simulated blog feeds produced HTTP 502 and zero results. The same
case now returns six items, HTTP 200 and a partial status. A browser check also covered a
total outage and a partial run with no items. Both left the previous result on screen and
neither added an archive entry. See [ADR 0029](decisions/0029-partial-runs.md) and
[the regression tests](../backend/tests/unit/test_partial_runs.py).

## Follow-up fixes completed on 13 December

The three findings below describe the original behavior. [ADR 0030](decisions/0030-run-and-judgment-integrity.md)
records the fixes and their limits. The follow-up passed `just check` with 126 tests.
The maximum-size settings case retained all 20 names and the 2,000-character statement
in 4,153 characters. A simultaneous edit also survived a refresh in a temporary directory.

### 1. Prevent a bad reply from rating the wrong item

**Reproduced.** [The batch parser](../backend/pipeline/judge.py#L105) subtracts one from
the supplied ID before indexing. In a two-item batch, ID `0` assigned a judgment to item
two. Negative indices can also select valid entries. A duplicate ID can overwrite a valid
verdict. A cached low fit can then suppress an unrelated discovery.

Require a list of objects and unique IDs in the inclusive range from 1 to the batch size.
Discard ambiguous IDs, keep unaffected entries and let heuristics cover the rest. Test
zero, negative, duplicate, missing and oversized IDs alongside a valid result. Check both
the returned judgments and cache writes. Do not clear existing judgments without a plan
for the resulting API demand.

### 2. Enforce the daily request cap across overlapping runs

**Reproduced.** With a daily cap of one, two [judge runs](../backend/api/feed.py#L357)
created before either finished each got one slot. Two mock calls were logged.
[Counting calls](../backend/storage/judgments.py#L66) and logging them in the endpoint's
finally block are separate operations. The Run button only protects one tab. The same
window can also cause duplicate judging and stale history.

For this single-process app, guard both POST routes with the same in-flight check before
planning searches. Release it after logging and saving, including on errors and cancellation.
Return a clear busy response for a second click. If concurrent runs are needed later,
reserve each attempt transactionally before dispatch, including retries. Never hold a
SQLite write transaction across a network request. Test two simultaneous requests against
one remaining slot and verify that a failed attempt also consumes it.

### 3. Protect the reader's persona

**Reproduced.** Saving three lines, `Before`, `## Topics I follow`, `After`, returned
HTTP 200 with only `Before`. [The API](../backend/api/feed.py#L503) rejects two reserved
headings. [The file reader](../backend/storage/persona.py#L39) also recognizes the third.
Reject all reserved headings consistently and test that a rejected edit leaves the file
unchanged. Serialize read-modify-write operations per domain and replace files atomically
so a simultaneous refresh cannot overwrite an edit.

**Reproduced.** A valid 2,000-character statement and 20 topics with 160-character
descriptions produced 4,524 characters even without related terms. The default profile
fit at 2,207. [Activity trimming](../backend/storage/persona.py#L110) cannot shrink the
header or counts. [The judge](../backend/pipeline/judge.py#L93) cuts at 4,500. Keep the
full editable file, reserve room for every enabled topic name, then budget descriptions,
terms and examples. Show the actual prompt excerpt in Settings. Test maximum-size inputs.

## Before evaluating a new ranker

| Finding | Evidence and proposed acceptance test |
| --- | --- |
| Archived explanations drift | **Reproduced.** Save an unjudged item, cache a verdict later, then reopen the first run. [The current cache join](../backend/storage/run_history.py#L115) now supplies a verdict. ADR 0023 permits this for display. Snapshot the verdict used at selection or label it as current. A replay must keep the original decision. |
| Domain judgments collide | [Cache keys](../backend/storage/judgments.py#L8) omit domain even though fit depends on the reader's interests. Only one profile ships today. Before enabling another, test that the same item can receive different fits in two domains. Keep the intentional policy on edits within a domain separate from this decision. |
| Impressions are ambiguous | [The renderer](../web/js/render.js#L277) numbers visible rows after lane and provider filtering. [Rating submission](../web/js/app.js#L213) sends position without the active filters. Record visible position, original rank and filter context separately. Test the same item in All and a filtered lane. |
| The archive omits alternatives | [Run storage](../backend/storage/run_history.py#L29) drops signals and stores selected items only. Start with a small offline fixture containing all candidates, timestamps, signals, effective config, pre-run history and judgments. Require identical output for an unchanged ranker before scoring changes. Use only reactions available before the run for affinity. Treat unrated items as unknown and report label coverage. |
| Paper repeat checks fixed in lanes-v3 | [History](../backend/storage/seen.py) now combines shown dates and actions across paper providers and versions. [Regression tests](../backend/tests/unit/test_new_sources.py) cover repeat suppression, badges and preserved archive IDs. |

Historical snapshots, extra event fields and cache key changes need a storage decision and
schema approval. The fixture and evaluation protocol can be developed independently.

## Smaller fixes with precise checks

- **Retrieval and scoring fixed in [lanes-v3](decisions/0031-ranking-inputs.md).** With a
  display limit of one, the mock HF adapter now supplies 40 candidates and the last can win.
  Rate lanes compare points per day. The configured term `open-weight model` now matches
  across punctuation variants. The full offline suite passed with 132 tests.
- **Latency.** [The two judging passes](../backend/pipeline/refresh.py#L255) can each start
  a fresh [75-second wait](../backend/pipeline/judge.py#L139). Transcripts and discussion
  calls precede it. Share one monotonic deadline across both passes and evidence collection,
  bound blocking calls, cancel and await pending tasks, and retain completed judgments.
- **Data volume.** A 100,000-character article body reached the live API response in full.
  [Feedback](../web/js/saved.js) and [ratings](../web/js/ratings.js) send the whole item
  back. Exclude judge-only bodies from public responses. Fetch history summaries first and
  load older runs on demand. Measure response bytes with a large synthetic archive.
- **Settings.** [Run](../web/js/app.js#L328) waits for writes only with Discover on.
  Saved topics also affect gates and the persona when Discover is off. Simulate a slow
  preferences PUT followed by Run and require a consistent settings revision.
- **Quota display.** [Pacific day bounds](../backend/storage/usage.py#L15) use one offset
  for both midnights. The spring transition test for 8 March 2026 returned 07:00 UTC as
  the start instead of 08:00 UTC. Compute both boundaries separately. Test 23- and
  25-hour days as well as ordinary winter and summer dates.

## Development priorities

Keep the single FastAPI process, SQLite transactions, settings revisions and vanilla
modules. The biggest complexity is concentrated in [feed.py](../backend/api/feed.py),
which mixes preferences migration, validation, judge budgets, persona updates and run
orchestration. After the regression tests land, separate run coordination from HTTP
mapping. Read reaction history once per run and reuse it for affinity, patterns and activity.
Keep SQL in storage and source-specific parsing in the adapters.

[CI](../.github/workflows/ci.yml) checks Python only. The fixtures and integration directories
contain placeholders. Add sanitized RSS, Atom and JSON examples for malformed and partial
responses, plus a small browser checklist for Run, filtering, ratings and history. Clear
both OpenRouter key names in tests because [the gateway](../backend/llm/gateway.py#L30)
accepts either. Freeze time in endpoint tests that combine fixed dates with age gates.
Record reproducible dependency versions before changing the test client. The current suite
passes with a Starlette deprecation warning.

**Verification for this change.** Baseline 114 tests. After the fix, `just check` passed
Ruff, formatting, mypy and 119 tests. The two changed JavaScript modules passed syntax
checks. The browser check used a temporary app instance with all fetchers replaced.

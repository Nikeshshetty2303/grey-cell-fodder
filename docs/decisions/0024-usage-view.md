# 0024 — Usage view

**Status:** accepted
**Date:** 11 Dec 2026

Settings → Usage shows, for each service with a limit, how much is used, the limit, and when it
resets. `GET /api/usage` builds it. Live lookups are cached for a minute, and Refresh skips the
cache.

| Card | Source | Resets |
|---|---|---|
| OpenRouter free models | Live: `GET /api/v1/key`, `free_model_daily_requests`. Counts everything using the key | Daily (shown as next UTC midnight) |
| Judge budget | `llm_calls`: this app's requests today against `LLM_DAILY_REQUESTS`, with failures noted | Midnight UTC |
| Tavily search | Live: `GET /usage`, plan usage and limit | With the billing period. The response has no date. |
| YouTube Data API | Estimated: the app counts its own requests (100 units per search, 1 otherwise) in `api_usage` | Midnight Pacific time |
| Keyless sources | Nothing to count | n/a |

- Neither live lookup costs requests or credits.
- Google exposes no quota reading for API keys, so the YouTube card is labelled an estimate. It
  misses anything else that uses the same project.
- Pacific time is computed from the US daylight-time rule, because Windows has no time zone
  database without an extra package.
- Schema version 7 adds `api_usage`. An HTTP hook on the run's client counts YouTube calls, so
  the source adapters are unchanged.
- The feed header shows a note when the judge budget reaches 80% or the OpenRouter free quota
  does. It names the reset time and links to this view. It is checked on load and after each run.
- Groq, Gemini, and OpenAI keys exist in `.env` but are unused, so they have no card.

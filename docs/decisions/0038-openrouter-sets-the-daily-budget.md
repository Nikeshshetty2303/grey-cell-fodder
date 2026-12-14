# 0038 — OpenRouter's free limit is the judge's daily budget

**Accepted 13 Dec 2026.** Amends [ADR 0023](0023-llm-judge-and-persona.md),
[ADR 0024](0024-usage-view.md) and [ADR 0035](0035-quality-bar-feed-size.md).

The judge kept its own count of requests against a cap of 60 a day, while OpenRouter allows
this key 50 free requests a day. The app counts every attempt, OpenRouter does not, and the
cap was set above the real limit. On 13 Dec the feed banner said 49 of 60 used while
OpenRouter said 46 of 50: the app believed it had 11 requests left when only 4 remained.

- Before judging, a run asks OpenRouter how many free requests the key has left today
  (`GET /api/v1/key`, which is free). A run may spend that many, and at most 12.
- If OpenRouter cannot be reached, a run spends at most 3, since the day's quota may be nearly
  gone.
- `LLM_DAILY_REQUESTS` is now optional and unset by default. Set it to keep part of a shared
  key's quota for other use; it then caps this app's own count as before.
- Every attempt is still logged in `llm_calls`. The Usage view drops the separate Judge
  budget card: the OpenRouter card shows the one count that limits the judge, with this app's
  failed attempts, and the feed banner warns from it.

The rule of a daily request budget (AGENTS.md, ADR 0023) still holds: the budget is the
provider's own limit, read live.

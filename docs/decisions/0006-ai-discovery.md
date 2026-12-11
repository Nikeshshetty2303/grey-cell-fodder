# 0006 — Opt-in AI discovery

**Status:** amended by ADR 0008; ranking and slot rules replaced by ADR 0021
**Date:** 5 Dec 2026

AI discovery defaults to off and is remembered in browser storage. On an enabled run,
the backend uses existing Hacker News and arXiv fetchers to search beyond saved targets.
The corresponding provider must be enabled. The normal target limits still govern the
usual results. Each discovery query requests up to five items.

Edit the topic terms and search queries in the domain profile (see ADR 0007). The combined
feed scores recency and topic matches in titles and snippets. Recency has a one-day
half-life for Hacker News and three days for other providers. Saved-target attribution
wins on duplicate IDs within a provider or identical item URLs. Discovered items show
their matching topic or originating search. The first ten slots include at most three
discovered items. Additional discoveries can appear after the first ten.

This heuristic uses the feed's existing item fields. Engagement and learned ranking
remain future work.

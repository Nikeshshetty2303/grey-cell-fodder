# 0008 — Shared provider limits and saved-target coverage

**Status:** accepted; selection now follows lane slots, and a provider limit caps its share of the feed (ADR 0021)
**Date:** 5 Dec 2026

A provider's item limit applies to all of its results. The pipeline merges saved-target
and discovery candidates, deduplicates by provider item ID or URL, and keeps the
matched saved-target IDs. Allocate coverage slots first, preferring items that cover
the most uncovered saved targets and breaking ties by score. Fill remaining slots by
recency and domain-topic score. Discovery competes for those slots without a separate
top-ten quota. A result can cover multiple saved targets. Targets with no results do
not count toward coverage. If coverage is short, show the number represented.

Fetch sizes are internal request budgets rather than display controls. Saved targets
fetch at least 10 candidates and up to 50 according to the provider limit. Discovery
queries fetch up to five each. Existing browser target-limit overrides are ignored.

AI Engineering's broad Hacker News and arXiv searches run under Discover. An enabled
provider can supply discoveries even with no saved targets. Specific user-added
searches still run with Discover off.

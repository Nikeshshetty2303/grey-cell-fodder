# 0033 — Keep bookmarks out and verify YouTube views

**Accepted 13 Dec 2026.** Amends [ADR 0028](0028-stricter-discovery-gates.md) and
[ADR 0032](0032-recommendation-memory.md). New runs use `lanes-v4`.

## Bookmarks

The current Saved library excludes its items from recommendations in that domain.
The exclusion uses the same paper identity across arXiv and Hugging Face. It survives
both clearing runs and resetting recommendation memory. Removing a bookmark removes
that exclusion. Post-reset opens, ratings and exposure counts still apply independently.

Only post-reset activity contributes to preference weights and generated persona activity.
A new save boosts the source and matching topics when available, subject to the existing
rating precedence. Removing a bookmark withdraws its save signal. Past runs, the library,
the shared judgment cache and the user's written preferences remain intact.

## YouTube

When a domain sets a positive view minimum, every YouTube candidate needs a known
view count at or above that minimum before shortlisting and final allocation. AI Engineering
sets 500. Channel size, upload time and following a channel grant no exceptions.
Subscriber counts can still inform the judge. Other providers remain eligible.

If the statistics call itself fails, no video can show a count, so the floor is skipped
for that run. The YouTube source report records the failure as "view counts unavailable",
which shows the run as partial instead of silently emptying the YouTube results.

Include the observed view count in each selected video's per-run reasons. Older runs
have no retrospective count. This requires no schema change.

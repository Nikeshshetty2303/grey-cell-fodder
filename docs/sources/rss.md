# RSS / Substack (`substack` in code; `rss` in the plan)

## Endpoint

Per publication: `{publication}/feed`, parsed with `feedparser`.

Publications come from two places:

- **Saved targets:** added in Settings → Sources & limits, either by pasting a publication URL
  or slug or by picking one from a public profile (ADR 0009). They are stored per domain in
  SQLite (ADR 0013). Server defaults live in `backend/config/sources.json`.
- **Public discovery:** Tavily search finds recent public Substack posts for the domain's
  Substack query. Off by default; enabled with `TAVILY_SEARCH_ENABLED` and `TAVILY_API_KEY`
  (ADR 0015).

## Fields used

`id` / `guid`, `link`, `title`, `author` / `dc:creator`, `published` / `updated`, `summary`,
`content[0].value`, `tags`.

## Mapping

- `external_id` = `id` or `guid`, falling back to the canonical `link`
- `canonical_url` = `link` (tracking-parameter stripping is planned but not built)
- `published_at` = `published`, else `updated`
- metrics: none native. Recency only.

## Quirks

- **Missing dates are normal.** Substack and some feeds omit `published`. Fall back to
  `updated`, then to `fetched_at`, and record that the date is estimated — otherwise recency
  sorting quietly lies. Confirm this fallback in the code before relying on it.
- `summary` is often truncated; prefer `content[0].value`. Both may contain HTML — strip tags
  for the snippet rather than storing markup.
- Paywalled posts expose only a teaser. Store what is public and do not attempt to fetch past
  a paywall.
- Same post can appear in multiple feeds; `guid` is per-feed, so dedupe on the canonical URL.
  A post found both by a saved feed and by Tavily counts as the feed item (ADR 0015).
- A dead feed must not fail the run. Per-feed status (200, 304, or error) is not recorded
  separately yet.

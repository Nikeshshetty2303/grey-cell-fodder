# RSS / Substack (`rss`)

## Endpoint

Per publication: `{publication}/feed`. Parsed with `feedparser`. Pinned list lives in
`backend/config/sources.yaml` under `rss.feeds`, one entry per publication with a `lane`.

## Fields used

`id` / `guid`, `link`, `title`, `author` / `dc:creator`, `published` / `updated`, `summary`,
`content[0].value`, `tags`.

## Mapping

- `external_id` = `id` or `guid`, falling back to the canonical `link`
- `canonical_url` = `link` after tracking-parameter stripping
- `published_at` = `published`, else `updated`
- metrics: none native. Recency only.

## Quirks

- **Missing dates are normal.** Substack and some feeds omit `published`. Fall back to
  `updated`, then to `fetched_at`, and record that the date is estimated — otherwise recency
  sorting quietly lies.
- `summary` is often truncated; prefer `content[0].value`. Both may contain HTML — strip tags
  for the snippet rather than storing markup.
- Paywalled posts expose only a teaser. Store what is public and do not attempt to fetch past
  a paywall.
- Same post can appear in multiple feeds; `guid` is per-feed, so dedupe on the canonical URL.
- Track whether a feed answered with 200, 304, or an error; a dead feed must not fail the run.

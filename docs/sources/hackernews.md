# Hacker News (`hackernews`)

## Endpoint

```
GET https://hn.algolia.com/api/v1/search?tags=front_page&hitsPerPage=60
```

One request returns the whole front page with points and comment counts. Do **not** use the
Firebase API (`/v0/topstories.json` + one request per item): that is 60+ requests for the same
data.

## Fields used

`objectID`, `title`, `url`, `author`, `created_at_i`, `points`, `num_comments`.

## Mapping

- `external_id` = `objectID`
- `canonical_url` = `url` when present, else `https://news.ycombinator.com/item?id={objectID}`
- `published_at` = `created_at_i` (unix seconds, UTC)
- metrics: `score` = `points`, `comments` = `num_comments`

## Quirks

- Ask HN / Show HN / job posts have no `url`; fall back to the item permalink.
- `story_text` posts carry content in the payload, not a page to fetch.
- Items drop off the front page quickly, so points are only comparable within a run. Snapshot
  them; never backfill.
- The front page is ~30 items; `hitsPerPage=60` is a safe upper bound.
- No key, no documented rate limit, but be polite: one request per run and a real User-Agent.

# Hacker News (`hacker_news` in code; `hackernews` in the plan)

## Endpoint

```
GET https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=N&query=...
    &numericFilters=created_at_i>{14 days ago},points>={min_points}
```

Saved targets and discovery queries both use this endpoint. `query` is the target's search
text (for example `LLM` or `AI agents`, from `backend/config/domains.json`), and `hitsPerPage`
is the target's fetch limit. Stories must be from the last 14 days. Discovery queries also
require the domain's `min_hn_points` (20 for AI Engineering). No key is needed.

The original plan read the Algolia front page (`tags=front_page`). The code does not use it.
Do **not** use the Firebase API (`/v0/topstories.json` + one request per item): that is 60+
requests for the same data.

## Fields used

`objectID`, `title`, `created_at`, `points`, `num_comments`. Items without a title or
creation time are dropped.

## Mapping

- `provider` = `hacker_news`; `content_type` = `post`
- `external_id` = `objectID`
- `url` = `https://news.ycombinator.com/item?id={objectID}`. The code always links to the HN
  discussion page. The story's own `url` is not stored yet, so the plan's mapping is not
  followed.
- `published_at` = `created_at`
- `signals.points` and `signals.comments` rank the item and appear in its reasons. They are live
  only and are not archived with the item.

## Quirks

- Ask HN, Show HN, and job posts have no outbound `url`, so the HN page is the right link
  anyway.
- Items drop off search results over time, so run history is the only record of earlier
  results.
- No key and no documented rate limit, but be polite: one request per target per run and a
  real User-Agent. The User-Agent with a contact email is not built yet (see
  `docs/phase-0.md` §0).

# arXiv (`arxiv`)

## Endpoint

```
GET https://export.arxiv.org/api/query
    ?search_query={query}&sortBy=submittedDate&sortOrder=descending&max_results={fetch_limit}
```

`search_query` comes from the saved target or the domain's discovery query in
`backend/config/domains.json`, for example `cat:cs.AI OR cat:cs.LG` or
`cat:cs.CL AND (abs:evaluation OR abs:agent OR abs:inference)`. Each target is one request.
The original plan used one combined query for all categories; the code does not.

Atom XML, parsed with `feedparser` in `backend/sources/_feed_parser.py`.

## Fields used

Entry `id`, `title`, `summary`, `author[].name`, `published`, `updated`, `arxiv:primary_category`,
`arxiv:comment`, `link[rel=alternate]`.

## Mapping (plan)

- `external_id` = normalized arXiv ID (`2411.01234`, version stripped). Version stripping is
  not built yet; `_feed_parser.py` keeps the ID as returned.
- `canonical_url` = `https://arxiv.org/abs/{id}`
- `published_at` = `published`
- snippet = `summary` (collapse newlines and double spaces; arXiv wraps text hard)
- metrics: none native. Recency only in Phase 0.

## Limits and quirks

- Documented courtesy limit: **1 request every 3 seconds**, single connection. Enforced in
  `backend/sources/arxiv.py` with a module-level lock and timestamp, shared by every arXiv
  request in the process. A shared limiter in `core/` is not built.
- 30,000-result cap per query; irrelevant at small `max_results`.
- 429s are reported even when under the limit. Honoring `Retry-After`, backing off, and
  caching responses are planned but not built. A 429 currently fails that target only.
- `title` and `summary` contain hard-wrapped newlines and runs of spaces — normalize before
  storing.
- The HTML abstract page is not the same as the PDF; Phase 2 fetches full text separately.
- Version suffixes (`v1`, `v2`) change the entry `id` but not the paper. Strip before dedupe
  (planned; see above).

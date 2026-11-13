# arXiv (`arxiv`)

## Endpoint

```
GET https://export.arxiv.org/api/query
    ?search_query=cat:cs.AI+OR+cat:cs.CL+OR+cat:cs.LG
    &sortBy=submittedDate&sortOrder=descending&max_results=100
```

One query covers all three categories, so cross-listed papers appear once. Atom XML, parsed
with `feedparser`.

## Fields used

Entry `id`, `title`, `summary`, `author[].name`, `published`, `updated`, `arxiv:primary_category`,
`arxiv:comment`, `link[rel=alternate]`.

## Mapping

- `external_id` = normalized arXiv ID (`2411.01234`, version stripped)
- `canonical_url` = `https://arxiv.org/abs/{id}`
- `published_at` = `published`
- snippet = `summary` (collapse newlines and double spaces; arXiv wraps text hard)
- metrics: none native. Recency only in Phase 0.

## Limits and quirks

- Documented courtesy limit: **1 request every 3 seconds**, single connection. Enforced by
  `core/ratelimit.py`, not by hope.
- 30,000-result cap per query; irrelevant at `max_results=100`.
- 429s are reported even when under the limit. Honor `Retry-After`, back off, and cache the
  response so a retry does not refetch.
- `title` and `summary` contain hard-wrapped newlines and runs of spaces — normalize before
  storing.
- The HTML abstract page is not the same as the PDF; Phase 2 fetches full text separately.
- Version suffixes (`v1`, `v2`) change the entry `id` but not the paper. Strip before dedupe.

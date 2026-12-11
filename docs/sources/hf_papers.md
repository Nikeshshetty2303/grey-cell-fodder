# Hugging Face Daily Papers (`hf_papers`)

## Endpoint

```
GET https://huggingface.co/api/daily_papers?limit=N
```

No key. `limit` goes up to 100, and `date=YYYY-MM-DD` selects a day. The response is a list of
entries with a `paper` object and a `numComments` count. ADR 0022.

## Mapping

- `external_id` = `paper.id`, which is the arXiv ID
- `url` = `https://huggingface.co/papers/{id}`
- `published_at` = `paper.submittedOnDailyAt`, falling back to `publishedAt`
- `snippet` = `paper.ai_summary`, falling back to the abstract
- `signals.points` = `paper.upvotes`, `signals.comments` = `numComments`

Entries without an ID, title, or date are skipped.

## Quirks

- The list is a firehose that includes vision and diffusion papers. The domain's anchors, the
  negative terms, and the Research lane's relevance floor keep it on topic.
- The same paper may also arrive from arXiv. The Hugging Face copy is kept.
- `githubRepo` and `githubStars` are present on some papers and are not used yet.

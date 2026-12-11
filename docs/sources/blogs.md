# Blogs (`blogs`)

Any public RSS or Atom feed, parsed with `feedparser` through the shared feed reader. ADR 0022.

## Curated defaults (AI Engineering)

OpenAI, Google DeepMind, Google Research, NVIDIA Technical Blog, Hugging Face Blog, Simon
Willison, Lilian Weng. Each can be switched off in Settings. Readers can add a feed over HTTPS.

## Mapping

- `external_id` = entry `id`, falling back to the link
- `published_at` = `published`. Entries without one are skipped.
- `snippet` = the entry summary

## Quirks

- No Anthropic feed exists (404), so Anthropic is not covered.
- The OpenAI feed is large (about 900 KB, over 1,400 entries). Only the newest are kept.
- Lilian Weng posts rarely, and her posts are evergreen. They fit Learn, not What's new.
- NVIDIA and OpenAI cover many non-AI-engineering topics. Items are judged by title.
- Some feeds, such as LangChain's, did not parse and are not in the defaults.

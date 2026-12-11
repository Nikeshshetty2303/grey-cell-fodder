# 0022 — Curated source pools

**Status:** accepted
**Date:** 11 Dec 2026

The feed relied on people the reader follows and on keyword searches. Neither supplies primary
sources such as model releases, or a community signal on papers. This adds three providers that
ship with a short curated list per domain, all without an API key.

## Providers

- **`hf_papers`**: Hugging Face Daily Papers (`/api/daily_papers`). Each paper carries upvotes, a
  comment count, and an AI summary, which becomes the preview. The item ID is the arXiv ID.
- **`blogs`**: any public RSS or Atom feed. AI Engineering starts with OpenAI, Google DeepMind,
  Google Research, NVIDIA's technical blog, the Hugging Face blog, Simon Willison, and Lilian Weng.
  Readers can add feeds over HTTPS. Feeds that resolve to an IP address, `localhost`, or a
  single-label host are refused.
- **`github`**: release feeds of `owner/name` repositories. The feed has no publish time, so the
  update time is used. At most three releases per repository are read, because some projects tag
  daily. AI Engineering starts with vLLM, Transformers, and the Model Context Protocol spec.

Not added: Anthropic (no feed), Reddit (blocked without OAuth), and alphaXiv. alphaXiv has no
public feed. Its only official route is an MCP server that needs an API key from the reader's
account, and it returns paper IDs only. It overlaps Daily Papers, so it waits.

## Curated targets

A catalog target marked `curated` is a pre-vetted pool, not a person the reader follows. The
domain profile chooses which catalog targets it uses. This changes the earlier rule that
providers ship without targets: that still holds for YouTube, Substack, arXiv, and Hacker News.

- A curated item faces the discovery gates. Anchors are matched against its title only, since a
  lab's descriptions always mention AI.
- It gets a 0.25 relevance prior, so a vLLM release clears a lane's minimum without a topic word.
- It is not counted as followed. Its badge says "From <source>", and it competes for discovery
  slots in each lane.
- The reader can switch each target off in Settings.

The same paper can arrive from arXiv and Hugging Face. The Hugging Face copy wins, because it
has upvotes and a summary.

## Lanes

- Research accepts `arxiv` and `hf_papers` and now weighs engagement, so upvotes help.
- What's new accepts `blogs` and `github`.
- Learn and Articles accept `blogs`.

## Quality fixes made with it

- Discovered videos older than a day with fewer than 500 views are dropped. Followed ones stay.
- Tests never touch the network. The new providers ship enabled, so tests that run the pipeline
  must switch them off, as they do for the older providers.

## Consequences

- A run now makes about 15 more requests. The OpenAI feed is large (about 900 KB).
- Lab feeds are broad. Some marginal posts pass, such as a company-name headline. Ratings and
  the anchors and negatives in `domains.json` tune this.
- Blog and GitHub items carry no engagement, so they rank on freshness, trust, and relevance.

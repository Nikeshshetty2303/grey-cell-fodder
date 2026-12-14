# 0036 — Keep launch posts, and widen the curated blogs

**Accepted 13 Dec 2026.** Amends [ADR 0028](0028-stricter-discovery-gates.md) and
[ADR 0022](0022-curated-source-pools.md).

## Launch posts

The judge rates a model launch such as "Introducing Gemini 4 Live" as a release, intro
level, with little substance. The thin-intro gate then dropped every such post from a
curated lab blog, and the intro depth penalty marked down any that remained. Launch posts
are short and introductory by nature, and they are what What's new is for.

Items the judge calls `release` or `news` are now exempt from the thin-intro gate and the
intro depth penalty, as they already were from the thin-pitch rule. They still need the
bar's fit, and the Learn and Articles lanes still exclude them.

## Sources

- Eugene Yan and Hamel Husain join the curated blogs. Both publish first-party feeds.
- Latent Space is now a followed Substack publication in the reader's settings. The old
  `latent-space` default no longer existed, so its saved "off" switch did nothing.
- Anthropic publishes no RSS feed (`/news/rss.xml` and `/rss.xml` return 404). With the
  reader's approval, four feeds generated from its pages by a third party
  (github.com/Olshansk/rss-feeds) join the curated blogs: Anthropic News, Engineering,
  Research and the Claude blog. Every item checked on 13 Dec linked to anthropic.com,
  claude.com or claude.dev. The feeds can lag or stop, which the run report shows as a
  failed target.
  Meta AI, Mistral, LangChain and Cursor offer no working feed either. Qwen's and Chip
  Huyen's feeds have not been updated since 2025.

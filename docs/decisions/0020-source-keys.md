# 0020 — Source keys follow the code

**Status:** accepted
**Date:** 11 Dec 2026

Provider keys are `hacker_news`, `arxiv`, `substack`, and `youtube`. They are the names used in
`backend/config/sources.json`, `domains.json`, the API, and the stored tables. The earlier plan
names `hackernews` and `rss` are retired. Docs that still use them are describing the same
sources under their original names.

Future sources follow the same rule: a lowercase `snake_case` key that matches the provider
name in code. The filenames under `docs/sources/` may keep the plan's short names.

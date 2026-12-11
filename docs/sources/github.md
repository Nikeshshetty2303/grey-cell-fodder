# GitHub releases (`github`)

## Endpoint

```
GET https://github.com/{owner}/{name}/releases.atom
```

No key. A target is `owner/name`. ADR 0022.

## Mapping

- `external_id` = the entry `id`
- `title` = `{target name} {release name} released`, because release names alone are like `v0.35.0`
- `published_at` = `updated`. Release entries have no `published` time.
- `snippet` = the release notes
- `content_type` = `repository`

## Quirks

- At most three releases per repository are read. Some projects tag daily.
- Monorepos can publish tags per package (`langgraph-cli==0.5.1`), which are noise.
  Claude Code and Ollama release almost daily, so they are not in the defaults.
- Defaults for AI Engineering: vLLM, Transformers, and the Model Context Protocol spec.

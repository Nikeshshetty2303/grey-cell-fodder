# Grey Cell Fodder

*Feed for the little grey cells.*

A personal, run-on-demand feed for AI engineering. Click **Run** and it pulls from sources you
choose, filters out the noise, and sorts what is left into lanes: **What's new**, **Learn**,
**Research**, and **Articles**. Each item says why it is shown. Early and single-user: it runs on
your machine, with no accounts and no background crawling.

- **Sources:** YouTube, Substack, arXiv, Hacker News, Hugging Face Daily Papers, lab and expert
  blogs, and GitHub releases.
- **Quality:** hype, off-topic, and repeat items are gated out before ranking.
- **Personal:** a topics list and an editable persona shape what you see. Your Useful, Skip, and
  Save choices feed back into the persona.
- **Optional judge:** free OpenRouter models rate fit and depth. Heuristics work without it.

## Run it

Install [uv](https://docs.astral.sh/uv/) and [just](https://github.com/casey/just), then:

```powershell
just install   # check environment and Git hooks
just dev       # http://127.0.0.1:8000
just check     # lint, types, offline tests
```

Copy `.env.example` to `.env` and add only the keys you want: `YOUTUBE_API_KEY` for YouTube,
`OPENROUTER_KEY` for the judge (free models only), and the Tavily settings for public Substack
search. The keyless sources work with no keys. Add the channels and publications you follow in
**Settings → Sources & limits**.

**Localhost only.** The API has no authentication and spends your API quotas. Keep it bound to
`127.0.0.1` and never commit `.env`.

## Docs

[`STATUS.md`](STATUS.md) for where it stands, [`docs/initial-plan.md`](docs/initial-plan.md) for
the idea and roadmap, [`docs/decisions/`](docs/decisions/) for the design decisions, and
[`AGENTS.md`](AGENTS.md) for rules for AI agents working in the repo.

## License

None chosen yet, so all rights are reserved.

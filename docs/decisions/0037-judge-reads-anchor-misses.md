# 0037 — The judge reads anchor misses, twenty items a request

**Accepted 13 Dec 2026.** Amends [ADR 0022](0022-curated-source-pools.md),
[ADR 0021](0021-lanes-and-quality-gates.md) and [ADR 0023](0023-llm-judge-and-persona.md).

## Anchor misses go to the judge

An item from a source the reader does not follow had to match an anchor term, or it was
dropped before the judge saw it. Curated items were matched on the title only. In one run
that dropped 107 items, 83 of them under 45 days old, including posts on agent swarms,
code review at speed, and safety evaluations.

While the judge is on, an item that misses the anchors now waits for a reading instead.
Each run adds the newest unread misses that some lane could take, at most 40 per 20 feed
items, after the usual shortlist so they never displace a likelier candidate. The judgment
decides whether the item stays. Unread misses are still held back, blocked words and hype
titles are still dropped, and with the judge off the anchors gate as before. The anchors
still order what the judge reads first. Judgments are cached, so a backlog is read once.

A first version (curated items up to 45 days old) ran on 13 Dec: off-topic drops fell from
107 to 67, the judge kept 8 of the misses at fit 3 or more, and one reached the feed.

## Larger requests

The free tier counts requests, not tokens, so the judge now sends 20 items a request
instead of 10. The reply limit grows with the group (200 tokens an item, at least 1,500).
If larger replies start failing or arriving cut off, go back to 10.

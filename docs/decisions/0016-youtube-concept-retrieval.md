# 0016 — Retrieve YouTube candidates from domain concepts

**Status:** accepted; the Concepts list became Topics in ADR 0025 (a topic's phrases drive YouTube).

Domains provide default concepts in `backend/config/domains.json`. Users can
edit the list in Settings → Concepts. Saved preferences replace the default list
for that domain, including an explicitly empty list. Concepts contain a name,
YouTube search phrases, related terms, and an activation switch. Related terms
are stored for the relevance phase.

When YouTube and Discover are enabled, one run searches up to three distinct
phrases. Each search requests up to fifteen results within the current 30-day
window. The planner gives different concepts a turn before reusing a concept,
and advances a per-domain SQLite rotation each time a search is planned.
Candidate IDs are deduplicated, preserving their originating phrases and
concepts. Selected-channel matches keep their existing target attribution.
Individual search errors leave the other searches available.

Run history shows search details beside each run, including query outcomes,
candidate counts, and which candidates made the live feed. The run archive
saves the query summary.
Run history uses a provider-aware details renderer so future providers can use
the same presentation for their retrieval reports.
The full comparison candidate list is returned for the live run and is kept
in that browser session's page state. An attempt with no feed items can still
show search details in Run history until the next attempt or reload.

Compare the concept plan with the previous broad query over the same time
window before changing the ranker or allocating selected and discovery slots.
This milestone leaves ranking, provider limits, persona, and LLM calls outside
the retrieval change.

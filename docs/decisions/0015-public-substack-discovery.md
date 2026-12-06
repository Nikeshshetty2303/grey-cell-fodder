# 0015 — Search public Substack posts with Tavily

Substack has one publication list under Sources. Discover uses the selected
domain's Substack query to find public posts on Substack-hosted publications.
Tavily is a search integration, and the app requests search results with
generated answers disabled.

Set `TAVILY_SEARCH_ENABLED=true` and provide `TAVILY_API_KEY` in `.env`.
The flag defaults to off. Restart the server after changing it. The Substack
provider and Discover must both be enabled for Tavily to run. Tavily failure,
a missing key, or an off flag leaves selected-publication fetching available.

Each run sends at most one basic query and considers up to twelve candidates.
The app prefers the post's own publication metadata and uses Tavily's date
estimate when necessary. Posts need a date within the past 30 days. Search
coverage is limited to indexed, Substack-hosted publications. Publications
with custom domains can still be followed through their feeds.

Discovered posts share the existing provider limit. If a selected feed also
returns a search result, the feed item takes precedence and counts toward
selected-target coverage. The legacy discovery publication list is folded
into Sources, retaining its activation settings. Existing Sources entries
take precedence on duplicates. This replaces the Substack design in ADR 0011.

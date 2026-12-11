# 0011 — YouTube and Substack discovery

**Status:** accepted; the Substack design is replaced by ADR 0015 and the YouTube search rules by ADR 0016
**Date:** 5 Dec 2026

Each Discover run makes at most one YouTube topic search for videos published in the
past 30 days, using the existing YouTube API key. If no key is configured, the YouTube
discovery query is skipped.

Substack discovery reads a separate, initially empty list of publications curated in
Settings for the current domain. Use publication links, slugs, or the existing profile
picker to add candidates to that list. The pipeline checks recent posts for matches
against the domain's topic terms. The list is stored in browser preferences and queried
only when both Discover and the Substack provider are enabled.

Both providers share their existing result limits across saved targets and discoveries.
Discovery does not qualify for saved-target coverage. A publication present in both lists
is fetched through the saved target when it is active.

# 0018 — Use YouTube search order for discovery slots

**Status:** accepted; the default order is now Relevance (ADR 0019). Slot allocation and display order are superseded by ADR 0021; the stats fetch is unchanged except that it now covers every candidate.

YouTube discovery requests one page per planned concept query, in the concept's search order
(Relevance by default, Most viewed when chosen; ADR 0019), within the existing 30-day publish
window. Queries take turns at each result position and duplicate videos keep the evidence from
every matching query. This supplies a deterministic order across independent search responses.

Apply the 30/70 allocation, selected-channel attribution, and backfill from ADR
0017. Choose discovery items in search order, then display them in that order
within the discovery positions in the mixed feed. Selected channels and other
providers keep their existing selection and relative order.

After selecting cards, batch their YouTube video IDs into `videos.list` requests
of up to 50 IDs. Show the public views, likes, and comments returned for the live
run. Missing or unavailable stats leave the cards usable. The counts are display
data and are omitted from stored runs and bookmarks.

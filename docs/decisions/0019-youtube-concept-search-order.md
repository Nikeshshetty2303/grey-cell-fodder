# 0019 — Default YouTube concept searches to Relevance

Relevance is the default for new concepts and saved concepts that have no search
order. A concept can use YouTube's Most viewed ordering for all its phrases via
Settings → Concepts. Keep the existing 30-day window, query budget and feed
allocation from ADRs 0016–0018.

Share a search when its normalized phrase and ordering match. If the same phrase
has different orderings, plan the requests independently within the existing
budget and deduplicate the resulting videos as usual.

Run history records the requested order for each query. Archived searches made
before this setting used Most viewed.

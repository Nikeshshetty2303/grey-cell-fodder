# 0034 — A memory reset also clears what the page shows

**Accepted 13 Dec 2026.** Amends [ADR 0032](0032-recommendation-memory.md).

ADR 0032 kept earlier ratings on cards and read marks in the browser after a reset. An item
skipped before the reset could then return in a new run still marked "Skipped", which read
as the skip being ignored.

The ratings endpoint now returns only ratings made after the domain's reset, and the page
clears its read marks when it resets. Rating rows stay in the database. Bookmarks, archived
runs and settings are unchanged. Read marks are not kept per domain, so a reset clears them
for every domain, and other browsers keep their own.

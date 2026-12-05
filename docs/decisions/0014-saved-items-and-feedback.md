# 0014 — Save feed items and record feedback

The Saved view lists explicitly saved items per domain, newest save first.
Saved items use the original display version and remain available after run
history is cleared. Removing an item from Saved records an unsave event.

Opens, saves, and unsaves are separate append-only events. Each event records
its original run, item version, displayed position, ranking version, surface,
and provider filter. The position counts visible rows in their displayed order,
including grouping and filtering. A normal or middle click on an item link
records an open. Opening an item in the Saved view records its originating run
with the Saved view's ordering version. Historical browser runs use an explicit
unknown ranking version. Demo feedback stays in the browser.

The server verifies archived item identity and uses the stored content version.
Version 3 of the SQLite database adds Saved and feedback tables. The run-history
clear operation keeps versions referenced by Saved or feedback. Feedback is
collected for later evaluation. It does not alter Phase 0 ranking.

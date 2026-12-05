# 0013 — Store source preferences in SQLite

Version 2 of the feed database adds one source settings record per domain.
It stores provider and target activation, limits, kept targets, kept Substack
discovery publications, and the Discover toggle. This supersedes browser
storage for these settings from ADR 0004.

On first use of a domain, the web app offers that browser's legacy settings to
the server if the domain has no saved settings. The server inserts only when
the record is absent, so another browser or a later retry cannot overwrite
settings that are already in SQLite. The original browser values remain intact.

Each edit saves with the revision the browser last read. A stale revision is
rejected so simultaneous tabs or browsers cannot silently overwrite each other.
Tabs queue their own updates. Session-only targets remain in page memory and
are sent with an individual run alongside saved preferences. Demo settings
are stored separately in the browser.

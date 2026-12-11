# 0007 — Domain profiles and settings

**Status:** accepted
**Date:** 5 Dec 2026

The application keeps a shared provider and target catalog in `sources.json`. Each
profile in `domains.json` selects catalog target IDs and defines its topics.
Discovery queries are derived from them (ADR 0025). Profiles use the existing provider adapters. AI
Engineering is the default and the first shipped profile.

The active profile controls which targets, limits, and discovery settings the refresh
uses and which history the browser shows. AI Engineering retains the prototype's
original browser keys so existing history and settings carry forward without copying
data. Other domains receive their own keys. Read marks and theme are shared.

Settings groups source controls, the active profile's discovery configuration and
toggle, and storage information. SQLite configuration follows the database design.
Older refresh clients can omit the domain or continue using the previous discovery
query parameter for the default profile.

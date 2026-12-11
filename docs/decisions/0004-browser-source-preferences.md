# 0004 — Browser source preferences

**Status:** accepted; partly superseded by ADR 0013 (saved settings now live in SQLite)
**Date:** 5 Dec 2026

The backend JSON configuration provides the default providers and targets. The source
manager keeps activation overrides and explicitly kept targets in browser local storage.
New targets stay in page memory until kept. Each Run sends preferences and temporary
targets with the refresh request, and the server applies them to a fresh copy of its
configuration. A refresh with no request body still uses the backend defaults.

The server assigns the target kind from the provider. Preferences are specific to the
browser and origin. ADR 0009 describes how user-added Substack publications are resolved.

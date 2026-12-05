# 0009 — Substack profile and publication entry

**Status:** accepted
**Date:** 5 Dec 2026

A user can paste a publication URL or slug directly, or look up a public
Substack profile by handle. The profile lookup reads the structured metadata
in the public profile page and returns its public publications for confirmation.
The browser stores the selected publication feed and keeps the existing session
and Keep behavior.

User-added feeds use HTTPS. Hosted publication links connect to Substack, and custom
domains connect through Substack's published custom-domain endpoint with the
publication hostname as the HTTP Host and TLS server name. Redirects are bounded,
validated, and restricted to feed paths through the same routing. Server-configured
feed URLs retain their existing request behavior.

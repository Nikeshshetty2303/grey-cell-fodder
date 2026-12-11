# 0003 — Vanilla web, served by the backend

**Status:** accepted
**Date:** 13 Nov 2026

## Context

Phase 0 needs one page: a Run button with live progress, a merged feed, source filters, a sort
toggle, and three feedback buttons. The original plan left the frontend open between Vite +
React + TypeScript and Next.js, which implies Node, a build step, a second process, and CORS
or a dev proxy.

## Decision

Ship `web/` as plain `index.html`, `styles.css`, and ES modules in `web/js/`. The backend serves
it with `StaticFiles(directory=WEB_DIR, html=True)` mounted at `/`, after the API routes. One
process, one origin, no bundler, no package manager, no CORS.

## Consequences

- `just dev` starts everything. No Node install, no lockfile, no build artifacts, no proxy
  config, no CORS middleware.
- No TypeScript and no hot reload: editing a module means refreshing the browser. Acceptable
  at this scale.
- State management is manual DOM code. Keep it in small modules (for example `api.js`,
  `render.js`, `store.js`, `sources.js`) rather than letting one file grow.
- `fetch` handles the JSON API. Live run progress over SSE (`EventSource`) is planned but not
  built: there is no stream endpoint, and a run returns once its request completes.
- The API contract lives in the backend's Pydantic models. Mirror it with JSDoc typedefs in
  `web/js/api.js` if the shapes get non-obvious.
- **Revisit if** Phase 3 (entity pages, notes, graph views) makes manual DOM work exceed the
  cost of a framework. That decision gets its own ADR; it does not reopen Phase 0.

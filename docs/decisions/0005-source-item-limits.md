# 0005 — Source and target item limits

**Status:** superseded by ADR 0008
**Date:** 5 Dec 2026

Each provider starts with 10 display slots. Each target starts with a fetch limit of
10, adjustable from 1 to 50 in Manage Sources. Limit overrides use the same browser
preferences as activation switches. The backend keeps the existing refresh response
body and identifies coverage exceptions in the `X-Source-Coverage` response header.

Allocate slots in rounds, one per target with items left. A partial round takes the
newest candidates first. Empty targets use no slots. Raise the effective provider
limit when needed to show one item per target with results. After selection, sort the
items by publication time for display.

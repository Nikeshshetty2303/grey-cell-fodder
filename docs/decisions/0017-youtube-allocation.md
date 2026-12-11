# 0017 — Allocate YouTube slots between selected channels and discovery

**Status:** superseded by ADR 0021

YouTube Discover reserves 30% of a finite provider limit for selected channels,
rounded to the nearest slot, and the rest for discovery. If both lanes have
eligible candidates and at least two slots are available, each lane gets at
least one. A single slot goes to a selected channel when available.

Deduplicate before allocating. A video also found in a selected channel counts
on the selected side. The selected lane gives distinct channels coverage within
its budget before filling by score. Unused slots are available to the other
lane. Display order follows the existing score. Discover off uses the existing
selected-channel coverage logic, and other providers keep their allocation.

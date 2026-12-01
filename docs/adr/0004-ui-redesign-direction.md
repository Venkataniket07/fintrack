# 4. UI redesign direction, scope and test infrastructure

Status: accepted by the owner (2026-12-01). Detail: `docs/ui-redesign/decisions.md` (the single source of truth for
what is approved, deferred and rejected) and `docs/ui-redesign/design-system.md`.

## Context
The interface grew screen by screen. An audit found layout defects on phones (Transactions columns, Rules overflow),
a Dashboard toolbar that overflows at tablet width, contrast gaps and small touch targets. The old rule "replicate
the mockup closely" no longer matches what the owner wants, and nothing in the repository could catch a layout or
accessibility regression before it shipped.

## Decision
- Direction: a premium financial workspace (direction C), with ranked-bar data visualisation from direction A and the
  two-line rows and bottom bar of direction B on phones.
- FinTrack stays dark-only for this upgrade. Tokens keep a primitive/semantic split so a theme can be added later.
- IBM Plex Sans and Mono stay. A display serif is evaluated, not chosen, and falls back to Plex.
- The category donut is replaced by ranked horizontal bars and a stacked bar for income allocation.
- Exact-rupee summary figures drop `.00`; transaction and financial detail views keep two decimals; money is never
  rounded.
- Nothing that changes what is calculated or stored belongs to the visual phases. Filtered totals, a persisted
  "reviewed" flag, a rule sentence editor, payee casing and bulk actions are separate, later decisions.
- The test infrastructure comes first (phase P0, no visible change): `@playwright/test` and `axe-core` as dev
  dependencies only (`@axe-core/playwright` is not approved), a seeded scratch server with invented data, layout,
  accessibility and visual specs, and a registry of known defects expressed as specific, individually named expected
  failures. Visual baselines are generated on CI from invented data and committed like code.
- The shell, Dashboard, Transactions and Rules need the owner's visual approval before they are built; secondary
  screens follow the design system.
- Delegation to project subagents is allowed under written routing rules; only the orchestrator commits, and
  nothing is pushed without a separate approval of the outgoing commits and files.

## Consequences
- Two new dev dependencies and their transitive packages; no runtime dependency changes.
- Mandatory rules (no horizontal overflow from 320 to 1920 px, contrast, target size, financial correctness) are
  scripted gates; taste rules are reviewed, never failing tests.
- A defect that is fixed makes its registry entry fail until the entry is removed, so the registry cannot go stale.
- CI gains a browser job; its first run needs a pushed branch.
- Working papers, prototypes, screenshots and per-phase evidence stay local; finalised decisions, specifications and
  this ADR are tracked.

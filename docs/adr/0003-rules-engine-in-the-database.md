# 3. Category rules live in the database, as versioned rulesets

Status: accepted by the owner at gate D1 (2026-11-23). Detail: `docs/upgrades/rules.md`.

## Context
Category rules are in `backend/categories.yaml`, read into a process-global object. Editing them means editing a
file and calling a reload that the UI never calls. There is no history, no preview that is tied to what is later
applied, and no safe place for a rule that something other than the owner proposes.

## Decision
- Rules move to the database as immutable, versioned snapshots (categories plus rules), one active at a time.
- The match language is a validated condition tree over a fixed list of fields and operations, with one action,
  `set_category`. No regex, no expressions, no SQL.
- Manual categories, `self_transfer` and the refund fallback stay built-in behaviours of the engine.
- A dry run is stored; apply takes its id and re-checks each row, skipping what changed since the preview.
- Apply runs in chunks whose cursor and change log commit together, so it can resume and be undone row by row.
- The cutover goes through the `rules_engine` flag (`legacy`, `shadow`, `db`) and a recorded parity corpus, so the
  old and new engines are proven equal before the new one decides anything.

## Consequences
- Migration 020 is additive; old code refuses the newer schema, so rollback is the flag or the pre-migration backup.
- During `shadow`, the rules run twice per recategorise.
- The YAML loader and `POST /api/categories/reload` go away after a soak the owner chooses.
- Reports keep reading category `kind` and `exclude_from_spend`, so totals do not move at cutover.

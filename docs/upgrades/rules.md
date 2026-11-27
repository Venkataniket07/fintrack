# Phase 1: rules engine (design, gate D1)

Status: approved by the owner at D1 (2026-11-23). Chunk size is fixed by measurement M1; the UI, the cutover to `db` and the removal of the legacy engine each need their own approval. Decisions R1-R6, each with design, alternatives, trade-offs, failure scenarios, tests and approval.

## 5. Phase 1: Rules Engine (rebuild in the database)

### R1. Legacy-to-database migration and parity
1. **Design**: migration 020 creates tables only. The YAML import is a separate explicit, idempotent step (`python -m app.tools.rules_import`, plus a UI button later) that runs in one transaction and writes ruleset v1 with `source=seed`, recording the YAML sha256. Cutover is staged by the `rules_engine` flag: `legacy` (today) -> `shadow` (DB engine evaluates alongside the legacy engine in `recategorize` and dry runs, writes nothing, logs divergence counts only) -> `db`. Each keyword group becomes one rule: one-word keyword = whole-word match, multi-word = phrase, `channels` = whole-channel match, kind side restriction becomes an explicit `direction` condition, priority = YAML order x 10. The facts builder calls the existing narration and subject code (`categorize._subject`, `narration`), so UPI/IMPS/NEFT/RTGS semantics are shared, not re-implemented.
2. **Alternatives**: keep YAML and add operators (no UI editing, no history, no approval flow for AI rules); seed inside `AFTER[20]` (a broken YAML would block startup and the migration); big-bang switch without shadow mode.
3. **Trade-offs**: shadow mode costs extra CPU in `recategorize` and some code that is later deleted; it buys proof of parity on your real data without me ever reading it. An explicit import step is one more action for you.
4. **Failure scenarios**: YAML invalid at import (refuse, report file and line, change nothing); orphan category keys on existing rows (stay "unknown" in reports as today, import reports the count, never invents categories); rules reordered by translation (priority from YAML order, tested by the corpus); import run twice (idempotent by checksum, second run is a no-op).
5. **Tests**: golden parity corpus equals new engine output; property test over generated keyword narrations; import idempotency; invalid YAML refused; shadow mode writes nothing and reports zero divergences on the corpus; totals invariant before and after.
6. **Approval**: you approve the design (D1) and the flip `shadow -> db` and the final removal of YAML code (two separate approvals). A parity tool for your real DB (`rules_parity`, counts only) runs only when you ask, against a copy you make.

### R2. DSL scope and preserved behaviour
1. **Design**: pydantic condition tree (`all` / `any` / `not`, depth cap). Fields: `subject`, `narration`, `payee`, `amount` (paise), `direction`, `account`, `channel`, `date`. Ops: `contains_word`, `contains_phrase`, `equals`, `starts_with`, `in`, `gt`, `gte`, `lt`, `lte`, `between`. No regex. One action: `set_category`. First match by priority wins. Built-in behaviours stay in engine code, not user rules: manual overrides (enforced in SQL by `set_categories`, plus the engine never proposes a change for a manual row); `self_transfer` for confirmed transfers (only moves rows whose key is none or `fund_transfers`); investments and transfers keep their meaning because category `kind` and `exclude_from_spend` are unchanged and still read by `reports._side`; refund fallback applies only to rules flagged `refund_eligible` (seeded true for keyword-shaped rules), a credit whose subject matches such an expense rule gets `refund_category`.
2. **Alternatives**: regex or RE2 (backtracking or a new dependency for little gain); Python expressions (unsafe); a user-editable refund flag per category only (cannot express amount rules).
3. **Trade-offs**: no regex limits expressiveness (a later RE2 addition is possible); explicit `refund_eligible` is one more field but removes ambiguity about what "ignore direction" means for arbitrary trees.
4. **Failure scenarios**: deep or huge tree (rejected at validation); rule referencing an archived or missing category (activation refused); contradictory direction on a refund-eligible rule (validation error).
5. **Tests**: schema validation matrix; evaluation property tests (priority order, `not`, `between` bounds, paise integers only); manual row never proposed; refund fallback cases; `self_transfer` rule; kind and direction restrictions.
6. **Approval**: DSL field and op list approved with D1.

### R3. Versioned rulesets (reproducible history)
1. **Design**: a ruleset is an immutable snapshot of categories plus rules: `ruleset(id, version, parent_version, state draft|active|retired, checksum, note, created_at)`, with `ruleset_category` and `ruleset_rule` rows copied per version. Edits go to a draft (copy-on-write). Exactly one `active` ruleset, enforced by a partial unique index. Activation validates the whole snapshot (schema, categories exist, no empty set) and swaps the active pointer in one transaction. `active_categories()` becomes a cached snapshot keyed by ruleset id. Every `rule_run` and `rule_run_change` records the ruleset id and the matched rule id, so "why is this category here" and "what did v7 do" are answerable.
2. **Alternatives**: mutable rules plus an audit log (cannot replay or reason about old runs); a `rule_id` column on `transaction` (touches the hot table, rejected for now).
3. **Trade-offs**: snapshots duplicate small rows per version; in return activation is atomic, replay is exact and rollback to a prior ruleset is a pointer swap.
4. **Failure scenarios**: two edits at once (draft carries a `version` for optimistic concurrency, loser gets 409); activate an invalid draft (refused, active unchanged); retention (retire old rulesets, keep the last N and any referenced by a retained run).
5. **Tests**: copy-on-write, only one active (concurrent activation test), checksum stable, activation validation, replaying a retained run's ruleset on its recorded facts gives the recorded result.
6. **Approval**: with D1.

### R4. Preview and apply consistency
1. **Design**: a dry run compares the active ruleset with a draft over all transactions and stores a `rule_run(kind=dry_run)` with per-row proposals (txn id, before key and source, after key, rule id; capped at a measured row limit, aggregate-only above it). Apply takes the `dry_run_id`. Inside each chunk transaction it re-evaluates every row and applies a change only if the row's current (key, source) equals the preview's `before` and the new result equals `after`. Anything else is skipped and counted as `stale`. The result reports applied, skipped_manual, stale and new rows. This reuses the `StaleRows` and `expected_rows_new` ideas already in the codebase. A dry run older than a TTL, or against a different active ruleset, is rejected with `preview_stale`.
2. **Alternatives**: apply recomputes blindly (can differ from what you approved); a global transaction epoch counter (touches every write path); lock the table during review (blocks imports).
3. **Trade-offs**: row-level checks cost an extra read per row; they guarantee that what is applied is a subset of what you saw.
4. **Failure scenarios**: import commits between preview and apply (new rows follow the active rules at import, not part of apply); a manual edit lands in between (row skipped as manual or stale); preview too large to store (aggregate-only, apply then re-evaluates and reports differences against the aggregate counts, refusing if the counts drift).
5. **Tests**: manual edit between preview and apply; import between them; changed draft; TTL expiry; aggregate-only mode; apply result counts add up to the preview.
6. **Approval**: with D1.

### R5. Chunking and partial failure
1. **Design**: apply walks transactions by id range (chunk size from M1, start at 2000). Each chunk is one `transaction()` that writes the category updates, its `rule_run_change` rows and the run's `cursor_txn_id` together, so the log always matches the applied work. Run states: `pending -> running -> completed | failed | cancelled`, then `undone` or `partially_undone`. The target ruleset is activated in the same transaction that creates the run, so new imports use the new rules immediately and there is no gap; rows behind the cursor are on the new ruleset, rows ahead are reconciled as the run proceeds. A failed or cancelled run is resumable from its cursor or undoable; `app_setting.ruleset_applied_id` records the last ruleset fully applied, and the Rules page shows "applying vN" until it matches the active one. Phase 1 runs this loop in the request thread (bounded by M1). Phase 2 moves it into a job handler with no change in semantics.
2. **Alternatives**: one big transaction (simplest and atomic, but holds the single writer lock; M1 may show it is fine at beta scale, in which case chunk size = everything); activate at the end (new imports would use old rules while rows move to the new).
3. **Trade-offs**: chunking allows resume and avoids 503 busy under load, but there is a mixed state while running.
4. **Failure scenarios**: crash after chunk k (cursor and log are in the same commit, so resume is exact); DB busy mid-run (chunk rolls back, retried); two applies at once (partial unique index allows one running run); chunk size too large (M1 bounds it).
5. **Tests**: fail injection between and inside chunks; resume gives the same end state as an uninterrupted run; concurrent apply rejected; mixed-state invariant (no row has a rule-assigned category from neither ruleset); totals invariant after completion.
6. **Approval**: with D1; chunk size from M1 is reported to you.

### R6. Undo, rollback and recovery
1. **Design**: undo of a run reverses its `rule_run_change` rows only where the row still equals `after` with `source=rule`. Rows changed since (manual edit, later run) are skipped and listed as conflicts. Undo is itself a chunked, resumable run (`kind=undo`, `undoes_run_id`), can undo only a completed or partially applied run once, and optionally re-activates the previous ruleset in its final transaction (checkbox, default on, only if the run's ruleset is still active). Reuse `category_before` / `restore_categories`. Change logs are kept for the last N runs (default 20); older runs cannot be undone. Rollback levels: (a) flip `rules_engine` back to `legacy` (valid until the legacy code is removed), then `reload` recategorizes rule rows from YAML and manual rows stay; (b) restore the pre-migration backup of the DB (documented, tested on a synthetic DB); (c) there is no rollback by running old code: `connect()` refuses a database whose `user_version` is newer than the code knows (tested in `tests/repo/test_connect.py`), so after migration 020 the old code cannot open the file. Levels (a) and (b) are the only ones.
2. **Alternatives**: full-snapshot restore of the category columns (would overwrite later manual choices); no undo (loses the safety net for AI-built rules).
3. **Trade-offs**: retained change logs use storage and bound how far back undo goes.
4. **Failure scenarios**: undo after manual edits (conflicts skipped and reported); undo interrupted (cursor, resumable); log pruned (undo refused with a clear code); rollback flag flipped after the YAML is edited (legacy rules then reflect the edit, documented).
5. **Tests**: undo restores exactly the applied rows; conflicts skipped; resumable undo; undo twice refused; pruning; flag rollback on a synthetic DB returns identical categories to the pre-cutover snapshot.
6. **Approval**: the legacy-removal step needs your explicit approval after a soak period you choose.

### Phase 1 steps and acceptance
1.1 core DSL, evaluator, facts builder, corpus (pure, `app/rules/`). 1.2 migration 020 and `repo/rules.py`, erase and backup lists. 1.3 import tool and parity tests. 1.4 shadow mode behind the flag. 1.5 services (draft, activate, dry run, apply, resume, undo). 1.6 API `/api/rules`, `/dry-run`, `/apply`, `/runs`, `/runs/{id}/undo`, `/runs/{id}/resume`, typed `RuleError`. 1.7 UI `pages/rules/` (needs your mockup approval; follows `plan/ui-mockup/index.html` and the taste skill). 1.8 cutover to `db` (approval). 1.9 remove `rules_file.py`, YAML loading, `/api/categories/reload` and the problem endpoint (approval), keep an export-to-YAML tool.
Acceptance: parity corpus and totals invariant pass; dry run, apply, resume and undo work on a scratch server with invented data; manual rows untouched in every test; READMEs and CHANGELOG updated.
Validation: `.\tasks.ps1 test-backend core`, `repo`, `api`; `test-impact` on changed files; `test-frontend rules`; `npm run build` and `npm run test:e2e` in `frontend/` (Node 24); scratch server walkthrough.
Rollback: flag to `legacy` until 1.9; restore backup after 1.9.

## Step 1.8: the `db` engine (approved 2026-11-24)
`services/active_rules.py` is the one seam. `rules_engine` is `legacy | shadow | db` (saved 0, 1, 2; `rules_mode db` is refused with no active ruleset; with `FINTRACK_RULES_ENGINE=db` and none stored the file's rules run and the log says so once). In `db` the active ruleset's categories (a `Categories` without keywords) and compiled engine are in force for imports, rows given back to the rules, confirmed transfers, reports, the kind filter, recurring and the CSV; `categories.yaml` is read nowhere at run time. `FINTRACK_RULES_APPLY` is removed: apply, undo and resume are allowed when the engine is `db`. An import classifies inside its transaction, after the account exists, so an `account` rule works for a new account. `POST /api/categories/reload` is 409 `use_rules_page`, `/problem` is null, and `GET /api/categories` no longer lists keywords or channels. The default stays `legacy`: the owner flips it after the shadow soak and a copy of the database. Rollback: `rules_mode legacy`, then reload categories; undo applies first; or restore the copy. No migration.

## M1 measurement (2026-11-23)
Invented rows (`app.tools.load_test.synthetic`, 5 accounts) inserted directly into a scratch database, today's `recategorize` and `set_categories`, Python 3.14, Windows laptop, not otherwise idle. The script was a throwaway outside the repo; `load_test` builds by importing, which would have taken far longer.

| Rows | Re-run the rules | Evaluate only | Write only, one transaction |
|---|---|---|---|
| 20,000 | 1.9 s (every row changes) | 13,700 rows/s | 0.3 s |
| 200,000 | 20.4 s (every row changes), 15.4 s (none change) | 9,400 rows/s | 4.9 s |

Write lock held per chunk when the chunk reads, evaluates and writes inside one transaction (the R4/R5 design), 200,000 rows:

| Chunk | Chunks | Hold median | Hold max | Total |
|---|---|---|---|---|
| 500 | 400 | 68 ms | 631 ms | 33 s |
| 1,000 | 200 | 105 ms | 584 ms | 25 s |
| 2,000 | 100 | 234 ms | 773 ms | 27 s |
| 5,000 | 40 | 550 ms | 4.9 s | 29 s |

Findings:
- Cost is linear in rows and dominated by evaluating the rules (about 75-110 microseconds a row), not by SQL.
- One transaction over all rows holds the write lock for the whole run, about 26 s at 200,000 rows, against a 10 s busy timeout: an import during an apply would fail. At 20,000 rows it is about 2 s.
- The 5,000 chunk had a 4.9 s outlier and the 500 chunk costs 30% more in total; 1,000 has the best median, the lowest maximum of the sizes that finish quickly, and the shortest total.
- Maximum holds are several times the median at every size (likely checkpointing and background load), so the design must not rely on the median.

Result: chunk size **1,000 rows**, a setting (`rules_apply_chunk`) the engine reads, not a constant. A run of 200,000 rows takes about 25 s; the owner's real database is expected to be far smaller, and `app.tools.load_test`-style measurement on a copy would settle it only if the owner asks. Runs above about 50,000 rows must be chunked; below that a single chunk would also be safe, so chunking costs nothing in correctness there.

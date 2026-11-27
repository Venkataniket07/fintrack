# Upgrade roadmap: rules, jobs and AI

Policy: [ADR 2](../adr/0002-upgrade-scope-and-policy.md). Design docs: [rules](rules.md) (gate D1), [jobs](jobs.md) (D2), [AI](ai.md) (D3). Status: Phase 0 done except the first CI result; D1 approved 2026-11-23, M1 done (chunk size 1,000, see rules.md), Phase 1 step 1.1 done (commit 1098fd6: `backend/app/rules`, hypothesis added), step 1.2 done (migration 020, `repo/rules.py`), step 1.3 done (commit 6878f7a: `app.tools.rules_import`, `services/rules_seed.py`, parity through the database), step 1.4 done (shadow mode, `rules_engine` flag, `app.tools.rules_mode`), step 1.5 done (`services/rules.py`, `services/rules_apply.py`: draft, activate, dry run, apply, resume, undo, startup recovery), step 1.6 done (`app/api/rules.py`, typed `RuleError`; apply, undo and resume need the `db` engine), step 1.7 done (`pages/rules/`, reactive-form rule dialog, preview and history; mockup `plan/ui-mockup/rules.html`; one draft at a time), step 1.8 done (the `db` engine: `services/active_rules.py`; approved 2026-11-24; the default stays `legacy` until the owner flips it after the shadow soak), step 1.9 done (the stored ruleset is the only rules; commit 7203669), D2 approved 2026-11-24 (J1-J6, APScheduler not adopted; build 2.1 to 2.5, then stop), step 2.1 done (commit 57bb3b7), step 2.2 done (worker runtime, `services/jobs.py`), step 2.3 done (backoff, reaper, startup recovery, cancel and retry), step 2.4 done (migration 022, `services/schedules.py`, `jobs.prune`), step 2.5 done (`import.after` as a job behind `jobs_after_import`, default `thread`; `app.tools.jobs_mode`), review done (2.6 approved with: rules apply, undo and resume as one job `rules.run` behind `jobs_rules_apply`, default `request`, the Rules page progress view goes with the 2.7 Jobs page mockup; post-undo hooks as their own step), step 2.6a done (`rules.run`), step 2.6b done (post-undo steps as `import.undo_hooks` under `jobs_after_import`); 2.6 complete, step 2.7 done (mockup `plan/ui-mockup/jobs.html` approved; `/api/jobs` commit 716d1a2, Jobs and Schedules pages commit fca0049, apply progress on the Rules pages commit e3071c0), step 2.8 done (approved 2026-11-27: the after-import thread, `finish_pending` and the `jobs_after_import` flag are gone; the steps after an import and after an undo are always jobs); Phase 2 complete. Earlier note: step 1.9 was next (remove `rules_file.py`, YAML loading, `/api/categories/reload` and the problem endpoint; needs your approval).

## 1. Context and ground rules
FinTrack is a beta, local-first, single-user app (FastAPI + SQLite + Angular). The goal is to add automation (rules, jobs) and then free-tier AI that proposes and explains, while deterministic code validates and executes.

Ground rules (from you):
- Beta: selective replacement is fine where it brings a demonstrable benefit. Keep FastAPI, SQLite and Angular.
- New libraries are allowed if each is justified (section 3).
- Your real financial data and migrations 001-019 are preserved. New work adds migration 020 onward. All tests use synthetic databases and invented data.
- Feature flags guard cutovers that carry migration risk.
- Real statements, personal data and secrets never appear in tests, fixtures, docs, logs or commits.

Findings that shape the design (from exploring the code):
- Rules today: `categories.yaml` -> `categorize.py` (`categorize`, process-global `active_categories()`) -> `services/categories.py` (`recategorize`, `reload_categories`). First match wins. Matching uses the counterparty "subject" on UPI/IMPS/NEFT/RTGS and the cleaned narration elsewhere. Direction is implied by category `kind`. `refund_category` fallback, and `self_transfer` applied by the transfer service. `transaction.category_source` is `none | rule | manual`, and `repo/transactions.set_categories` never overwrites a manual row (SQL CASE). Reports treat a row whose category key is missing from the file as "unknown" (in no total).
- Jobs today: `services/after_import.py` is one daemon thread, an in-memory deque, and `import.hooks_done_at` as the only persisted state. A failed step is retried only at the next start (`imports.finish_pending`). Post-undo hooks and `recategorize` run inline in the request. `main.py` takes a `process_lock` (one process per database). Nothing is scheduled.
- DB: `connect()` per call (WAL, autocommit), `transaction()` = `BEGIN IMMEDIATE` plus nested savepoints, numbered migrations with a pre-migration backup (newest 3 kept), `repo/moves.py AFTER[n]` data moves. SQLite 3.50.4 in the venv, so `RETURNING` and `UPDATE ... FROM` are available. `repo/erase.py` and `repo/backup.py` list tables, so each new table must be added there.
- Reusable: `StaleRows` pattern and `category_before` / `restore_categories` in `repo/transactions.py`, `reports.summary` and `reports._side`, `list_page(TxnFilter)`, `recurring.detect`, `open_read_only`, request-id logging, `app_setting` (integers only).
- Env: venv is Python 3.14, CI is 3.12. Support both.



## 2. Roadmap, design gates and dependencies

| Step | What | Depends on | Gate before it starts |
|---|---|---|---|
| G0 | Approve this plan and ADR 2 (scope, dependency policy, outbound AI call, real-data policy) | none | **You approve** |
| P0 | Foundation: CI result, baseline, safety-net tests, doc split | G0 | none |
| D1 | Rules design doc and ADR 3 | P0 | **You approve design** |
| M1 | Measure rule apply on a synthetic large DB (`app.tools.load_test`) to fix chunk size | D1 | none |
| 1.1-1.9 | Rules engine implementation (section 5) | D1, M1 | UI mockup, cutover and legacy-removal approvals |
| D2 | Jobs design doc and ADR 4 | D1 (needs the rule-run model for the `rules.apply` handler) | **You approve design** |
| 2.1-2.8 | Jobs engine implementation (section 6) | D2, rules 1.5 | UI mockup, legacy-thread removal approval |
| D3 | AI gateway design doc, ADRs 5 and 6, provider terms check (dated) | D2 | **You approve design** |
| S3 | Spike: one synthetic scenario on Gemini and Cloudflare free tiers | D3 | **You supply keys and run it** |
| 3.1-3.7 | AI gateway implementation (section 7) | D3, S3 | Settings UI mockup |
| 4 | NL rules | 1, 3 | re-plan |
| 5 | Investigation agent | 3 plus analytics gaps | re-plan |
| 6 | Anomalies | 2 (scheduled jobs), 5 optional | re-plan |
| 7 | Adaptive PDF parsing | P0 only. Integrity checks can be pulled forward at any time | re-plan |
| 8 | Durable approval workflows | 2, 4 | re-plan |

Order rule: deterministic before probabilistic. Phases 1 and 2 are useful with no AI at all.



## 3. Engineering process, flags, libraries

**Process per step**: tests first, one commit, app left working, module README and CHANGELOG updated in the same commit, pyright on changed files, no Co-Authored-By line. Plan status uses "done".

**Architecture vs implementation**: decisions in this file become ADRs (context, decision, consequences). Schemas, function names and chunk sizes live in the design docs and may change without a new ADR.

**Migration policy**: additive migrations only for the upgrade (new tables, indexes). No column rewrites on `transaction`. Each migration is tested on a synthetic DB at version 019 with rows, and on an empty DB. Before the first run on your real DB the automatic pre-migration backup applies. Before cutover steps I will ask you to make a manual copy of your DB (file copy, I never open it).

**Feature flags** (integers in `app_setting`, overridable by env var for tests, removed after soak):
- `rules_engine`: `legacy | shadow | db`
- `jobs_after_import`: `thread | jobs`
- `jobs_rules_apply`: `request | jobs`
- `ai_mode`: `off | synthetic | real` (permanent, not a cutover flag)

**Libraries** (each must earn its place):

| Library | Where | Verdict | Why / alternative |
|---|---|---|---|
| pydantic 2 | rules DSL, AI schemas | already installed via FastAPI | discriminated unions give the validated condition tree; no new dependency |
| hypothesis | dev, Phases 1-2 | adopt after checking `tests/fuzz/` first | property and state-machine tests suit DSL evaluation, job state transitions and handler idempotency; alternative is hand-written loops |
| httpx | Phase 3 | promote from dev to runtime | Cloudflare REST and uniform timeouts; `breach_online` stays on urllib |
| google-genai | Phase 3 | adopt, behind our `Provider` interface | typed responses and tool-call support; replay is recorded at our interface, so the SDK does not hurt CI. Fallback: plain REST over httpx |
| APScheduler | Phase 2 scheduler | evaluate only; do not adopt unless a gate criterion is met (J6) | our table owns persistence and catch-up; APScheduler would only supply trigger maths |
| croniter / cronsim | Phase 2 | only if cron expressions are needed | intervals and daily-at cover v1 |
| RE2 bindings | rules regex | defer | v1 DSL has no regex, so no backtracking risk |
| Huey, Dramatiq, Celery, procrastinate | jobs | rejected | broker or Postgres assumptions, or no lease fencing and no history we control |
| LangGraph / pydantic-ai | AI | rejected for now | hides the loop you want to learn; revisit in Phase 8 |
| pytest-socket | dev | not adopted | a 15-line autouse fixture blocks sockets |



## 4. Phase 0: validate the foundation
Steps: (1) push and read the first CI run, fix findings. (2) Record the baseline: full suite and pyright. (3) ADR 2 and the CLAUDE.md dependency and network lines (done, approved 2026-11-23). (4) Split this plan into ADRs and design docs. (5) Safety-net tests listed below. (6) Create `.claude/skills/financial-invariants` and `verify-change`.

Safety-net tests:
- **Parity corpus**: invented narrations with the expected category from today's `categorize`, covering every keyword, phrase vs word, channel rules, UPI subject-only matching, debit/credit side restrictions, refund fallback, and `self_transfer`. Generated once from the legacy engine and committed.
- **Totals invariant**: `reports.summary` and `monthly` totals for an invented ledger stay fixed, including excluded and invested groups.
- **Recovery**: kill the after-import worker mid-hook (synthetic DB), restart, `finish_pending` completes it.
- **Higher schema version**: what the current code does with a DB whose `user_version` is newer than it knows (decides the rollback procedure in R6).

Acceptance: CI green on Windows and Ubuntu; baseline recorded; ADR 2 approved; parity, totals and recovery tests committed.
Validation: `.\tasks.ps1 test`, pyright diagnostics, CI run.
Rollback: none needed, tests and docs only.



## 8. Phases 4-8 (outline; each gets its own design gate and re-plan)
- **4 NL rules**: model output must validate against the Phase 1 DSL, then dry run, diff, your approval, save with `source=ai`. Never SQL or Python. Uses R3 versioning and A2 budgets.
- **5 Investigation agent**: read-only tool registry on `open_read_only` connections; bounded steps; new queries needed (category totals per period, payee history, report-line drill-down); transfers and investments excluded through `reports._side`; A7 contract.
- **6 Anomalies**: deterministic detectors as scheduled jobs (period spike, median/MAD outlier, recurring cost increase via `SeriesView.drift_paise`, missing recurring via `missed_check`, same-day duplicates which import dedupe keeps on purpose); AI only explains; never labels fraud.
- **7 Adaptive PDF parsing**: first add the missing integrity checks (per-file duplicates, per-page coverage, row completeness, a warning when a profile-less PDF's chain starts from a derived opening balance); then candidate profiles (heuristic first, AI on structure only), verified by those checks, saved as a versioned profile after your review.
- **8 Durable approval workflows**: proposals stored as job state, re-verified against current transactions before apply, failure injection, multi-worker only if justified.



## 9. Approval register
| When | What you approve |
|---|---|
| G0 | this plan; ADR 2 (dependency policy, outbound AI call, real-data policy) |
| D1 | rules design: DSL fields and ops, versioning, preview/apply, undo, retention |
| M1 | chunk size, reported to you |
| UI1, UI2, UI3 | mockups for Rules, Jobs, AI settings |
| 1.8 | flip `rules_engine` to `db` (after you copy your DB) |
| 1.9 | remove YAML and legacy engine code (after your soak period) |
| D2 | jobs design incl. APScheduler verdict; later 2.8 removal of the legacy thread |
| D3 | AI design: allowlist, budgets, redaction table, disclosure wording |
| S3 and 3.7 | you provide keys and run live checks; I never see them |
| Before each of phases 4-8 | re-plan |

## Phase 0 record
- Baseline, 2026-11-23, Python 3.14 venv, Windows: `.\tasks.ps1 test-backend` gave 3625 passed, 18 deselected (the `real` marker), 1 warning, in 16m13s. It was collected before the parity and totals tests were added. Pyright on the new files: 0 errors.
- Warning: Starlette's TestClient says `httpx` is deprecated and suggests `httpx2`. Check before promoting httpx to a runtime dependency (Phase 3).
- Safety nets: parity corpus and totals invariant added (commit 7a730e3). Recovery after a failed after-import step and the refusal of a newer `user_version` were already tested (`tests/api/test_hooks_finish.py`, `tests/repo/test_connect.py`). A process-kill test is missing and belongs to Phase 2 (J5).
- Open: the first CI run needs a push (the owner's go-ahead); the frontend suite baseline; ADRs 3 to 6, written at gates D1 to D3.
- M1 (2026-11-23): chunk size 1,000 rows; method and numbers in `rules.md`.

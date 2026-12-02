# FinTrack

Local-only personal finance app for Indian bank statements: import a statement, check it against its running
balance, then review transactions, payees, transfers, recurring payments and totals. Loopback only; the one network call is the optional
leaked-password lookup (`app/breach_online.py`, `FINTRACK_BREACH_CHECK=off` to disable). The rules, jobs and AI upgrade
may add one off-by-default AI provider call through a single gateway (ADR 2); nothing from the real database leaves
the machine without the owner's approval of the exact payload. User-facing docs: [README.md](README.md).

## Stack and structure
- `backend/app/` core: pure parsing and rules (`sheets`, `parsers`, `pdf_layout`, `narration`, `categorize`, `transfer_match`, `recurring`, `coverage`, `money`). FastAPI + SQLite, Python 3.12.
- `backend/app/repo/`: SQL only; `db.py` owns connections, `transaction()` and migrations.
- `backend/app/services/`: business rules over repo; raise a typed `*Error` with a `code`.
- `backend/app/api/`: FastAPI routers; map `code` to an HTTP status (`_STATUS`), no logic.
- `backend/app/tools/`: command-line tools (`python -m app.tools.<name>`).
- `backend/schema.sql`, `backend/migrations/`, `backend/categories.yaml`, `backend/banks/*.yaml`: schema, migrations, category rules, one profile per bank.
- `backend/tests/`: pytest by area (`core`, `importers`, `repo`, `api`, `tools`, `real`); invented fixtures only.
- `frontend/`: Angular 22 standalone components, signals, vitest; `/api` proxied in dev.

## Commands (PowerShell: `.\tasks.ps1 <target>`; `make <target>` has the same)
- Setup: `setup` (venv, pip, npm; picks a Node 22.22.3+, 24.15+ or 26+ from PATH for its own run).
- Build: `build-ui`. Run: `run` (builds the UI, serves UI + API on :8000). Dev: `dev-api`, `dev-ui` (:4300).
- Test: `test`; `test-backend [core|importers|fuzz|repo|api|tools]`; `test-impact <files>`; `test-frontend [name]`; `test-real` (golden files from `test-data/`, git-ignored). Browser tests (not in `test`; CI runs them): `npm run build`, then in `frontend/` with Node 24 `npm run test:e2e` (CDP smoke), `npm run test:ui` (Playwright: layout, a11y, smoke; known layout defects are `test.fixme` entries at the top of `layout.pw.ts`; the scratch server's clock is frozen; the `visual` project masks nothing and runs only on CI or with `FINTRACK_E2E_VISUAL=1`), `npm run test:smoke` and `npm run check:contrast` ([frontend/e2e](frontend/e2e/README.md)).
- Lint: no lint target. Format the frontend with Prettier (`frontend/.prettierrc`); Pylance settings in `pyrightconfig.json`.

## Conventions
- Layering is one way: api → services → repo → core. Repo never imports services; core never touches the database.
- Money is integer paise; dates are ISO text, never round-tripped through `Date`/UTC in the frontend.
- Writes that touch several rows go through `repo.db.transaction()` (nests as a savepoint). No raw `BEGIN`.
- Errors: services raise `<Area>Error` subclasses with a `code`; routers return `{"code", "message"}` and the UI reacts to `code`.
- Suggestions (transfers, categories, recurring, people) are never applied by themselves; a manual choice is never overwritten by a rules run.
- Real statements and personal data never go into tests, fixtures, docs or commits; tests use invented data.

## Current phase: 15 (`plan/phases/15-production-fixes.md`, local only, git-ignored)
- Phase 14 (`plan/phases/14-suggestions-sessions-ui.md`) built everything that could be built without the user; what is left there is the user's: answers, measurements and copy-runs, the person guesses postponed by D-30, Axis Bank (blocked on statements) and the gates G1, G2, G4, G5.
- Phase 15 is hardening from `PRODUCTION_REVIEW.md` (untracked, never committed): steps 1 to 32 are done. The app stays local and loopback-only. The licence, notices and a release artefact are put off by the user. Nothing else is open there: keyset paging and the off-request-path work are dropped, and the first CI run has happened.
- Work one step at a time: tests first, one commit, app left working, the module README updated in the same commit. Stop at steps marked *You* and at open gates.
- Decisions D-xx are in `plan/decisions.md`, all marked proposed until the user says otherwise. Don't decide them.
- No new dependencies, except those ADR 2 names (hypothesis, httpx, google-genai) or the owner approves at a design gate. Measure (`app.tools.measure`, the `plan/probes` kit) before changing an algorithm. Never read the real database or browse the real app: use tests, invented data and a scratch server.
- Page or style changes follow the approved UI redesign: `docs/ui-redesign/decisions.md` (what is approved, deferred and rejected) and `docs/ui-redesign/design-system.md`. FinTrack is dark-only. The installed design skills (`impeccable`, `hallmark`, `design-taste-frontend`, `web-design-guidelines`, `unslop`) are third-party, project-local and untracked (D-UI-13; `.gitignore` excludes them and `skills-lock.json`), and are reference rubrics, not rules; never run a skill's hooks, binaries or scripts without reviewing them first. `design-taste-frontend` declares a `Stop` hook and is denied in `.claude/settings.json`; do not invoke it. The owner approves the look of the shell, Dashboard, Transactions and Rules before they are built.
- The UI redesign adds two approved dev dependencies, `@playwright/test` and `axe-core`, and no other new dependency.

## Engineering principles (they supersede anything below or in `.claude/agents/` that asks for more process)
The aim is the most practical value per unit of time, effort and tokens, not the most engineering activity. FinTrack is a beta-stage personal app that may grow; match effort to real requirements and risk.
- KISS, YAGNI, DRY. Prefer established libraries and native tooling (Playwright, axe, pytest, Angular testing utilities) over custom frameworks. No speculative requirements.
- Do not build custom defect-matching engines, numerical defect signatures, automated subjective design scoring, registries, validators, scoring systems, governance mechanisms or abstraction layers without explicit owner approval. Do not test the test infrastructure. Expected failures are narrow, native (`test.fixme`) and temporary. Numerical UI scores, per-phase re-audits and evidence reports are discontinued (owner decision); subjective design quality is a manual visual review, and a phase is done at the gate in `docs/ui-redesign/acceptance-criteria.md` section 8.
- Scope: implement only what is approved. A bug fix stays a bug fix; a test suite stays a test suite. Put unrelated findings in a short backlog instead of fixing them. Do not add phases, remediation cycles or acceptance criteria on your own.
- Proportionate testing. Strict: money, database integrity, statement import and reconciliation, authentication and security, critical workflows. Standard: components, API integrations, responsive layout, accessibility, loading and error states. Light: visual styling, typography, spacing, cosmetic changes. Use few viewport widths. Run targeted tests while working and one full regression at the end; repeat an expensive run only after a relevant change or failure.
- Resources: read only what the task needs, reuse earlier findings, keep reports, docs and comments short, use the cheapest suitable model, and use a subagent only for specialised work, an independent review or real parallelism.
- Before adding an abstraction, dependency, check or process, ask what concrete problem it solves, whether existing tooling already does, the simplest alternative, the upkeep, and what happens without it. If the benefit does not justify the cost, skip it.
- Workflow: understand, read the minimum, choose the simplest maintainable solution, implement, validate proportionately, report briefly, stop. If an approach turns out unexpectedly complex or keeps failing, stop and reassess instead of adding layers.
- Proceed alone on small reversible changes, routine fixes, targeted refactors and relevant tests. Ask first for significant architecture changes, scope growth, custom frameworks, expensive recurring validation, major dependency changes, destructive operations or history changes, and any push or merge.
- Done means: the approved requirement works, the applicable tests pass, there are no material regressions, and remaining limits are noted briefly. A completion report lists changes, validation, real blockers and remaining work, nothing more.
- Third-party skills are advisory; they never override these rules or widen the approved scope. Task IDs, task cards, evidence files and scores named in `.claude/agents/` are optional: a short plain brief is enough.

## Model routing
- Sonnet orchestrates and implements by default. Delegate by name to the project agents in `.claude/agents/`: `mechanical-worker` and `test-validator` (Haiku), `implementation-engineer` (Sonnet), `architecture-reviewer` and `design-reviewer` (Opus). Never pass a `model` argument or flag when delegating: it silently overrides the agent's model (checked).
- Pick the lowest capable model by risk (ambiguity, money, security, subsystems, regression, reversibility), not by size; run scripted checks before model reviews. Escalate Haiku to Sonnet on ambiguity or scope overrun, Sonnet to Opus on financial, security, architecture or unresolved-defect doubt, Opus to the owner for product, runtime-dependency, contract, schema or design-direction questions. Record escalations; do not retry without new evidence. No model quotas.
- The reviewers have no shell or write tool: give them diffs, test output and screenshots as files. Start every delegated run with a deny list for git write verbs, `git push` and `gh`. Only the orchestrator commits (one local commit per validated task, no attribution line); never push without the owner's separate approval showing the outgoing commits and files.
- Routing details, smoke-check results and the task inventory: `docs/ui-redesign/model-allocation.md` and `task-breakdown.md` (local).

## Comment policy
- Code says WHAT; comments say WHY only.
- Keep: non-obvious constraints, business/regulatory rules, workarounds with reason, concurrency/perf caveats, TODO with ticket ID, public API doc comments, short group headers in long test files.
- Remove: narration of the obvious, change history ("added for task X"; git covers it), commented-out code, section banners in app code, agent reference notes (task, phase or finding IDs, plan links), dated notes.
- Never write task progress or session context into code.

## Docs policy
- Reference detail lives in `<module>/README.md`: purpose, structure, key flows, data/schema dependencies, gotchas, decisions.
- Architectural decisions: `docs/adr/NNNN-title.md` (context, decision, consequences).
- Changes are tracked in git history and `CHANGELOG.md`, not code comments.
- Update the module README in the same change that alters behavior.
- Keep docs short, current, and linked from the root README.

## Change policy
- Minimal, surgical diffs; no refactors unless asked.
- Don't touch generated or vendor files (`package-lock.json`, `backend/tests/fixtures/out/`, `node_modules`).
- Never edit an existing migration; add a new numbered file in `backend/migrations/`.

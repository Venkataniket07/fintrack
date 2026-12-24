# Implementation plan

Revised 2026-12-01 after decisions D-UI-1 to D-UI-13 ([decisions.md](decisions.md), which wins over this file). Planning only: nothing here has been started, installed, committed or pushed. Direction: **C with A's data rules and B's phone patterns, dark-only**.

## 1. Ground rules

These come from `CLAUDE.md`, the project memory and the project skills, and apply to every step:

- **One step at a time.** Tests first, one commit per step, the app left working, the module README updated in the same commit. Stop at the visual-approval gates in [decisions.md](decisions.md#agent-autonomy-once-implementation-is-authorised).
- **Beta, local, loopback.** Significant restructuring is allowed. **Do not** add abstraction, folders or components before a screen needs them, and do not rebuild a working component without a measurable benefit (a failing criterion, a measured defect, or a removed duplicate).
- **Build reusable pieces incrementally.** A primitive is created by the first screen that needs it, in that screen's commit series, with its spec. No component library phase.
- **Visual and functional work stay separate**, in separate commits (Track F, [section 3](#3-track-f-functional-enhancements-and-backend-contracts)).
- **No new dependency** beyond `@playwright/test` and `axe-core` (dev only, D-UI-4). Runtime dependencies, database changes, financial-logic changes and major departures from the direction need your approval first.
- **Real data never enters tests, fixtures, docs, screenshots or commits.** Use invented data and a scratch server; never open the real database or browse the real app.
- **Existing migrations are never edited.** The visual redesign needs no migration; anything that would is a Track F item and a decision.
- **Run `verify-change` before calling a step done**: failing test first, `.\tasks.ps1 test-frontend <name>`, pyright diagnostics on any changed Python (none expected), `npm run build`, the browser checks, README and CHANGELOG updated, one local commit with **no attribution line** (your memory rule overrides the harness suggestion), never push without your go-ahead.
- **Financial invariants** (`financial-invariants` skill) apply to any step that changes how a figure is shown: every row is in exactly one report place, left-out rows stay visible and labelled, a manual category is never overwritten, suggestions are never applied by themselves.
- **Comments say why only; no phase or task IDs in code.** Mark finished, committed steps "done" in this plan (your wording rule).

## 2. Phases

Estimates are **working days for one developer who knows the code**, unmeasured, with a plus or minus 40% error. They are judgement, not data; re-forecast after P1 and after step 3.1 using the days actually taken.

| Phase | Priority | Goal | Days | Depends on | Your gate |
|---|---|---|---|---|---|
| **P0** | 1 | Baseline and regression infrastructure (no visible change) | 6–9 | none | none |
| **P1** | 2 | Critical responsive and accessibility defects, in today's look | 4–6 | P0 | none |
| **P2** | 3 | Dark-mode design foundations | 3–5 | P1 | approve the palette sheet and category colours |
| **P3** | 4 | Application shell, Dashboard, Transactions, Rules | 24–31 | P2 | visual approval of each of the four surfaces, twice (mockup, built) |
| **P4** | 5 | Remaining screens | 22–29 | P3 | none (escalate significant deviations) |
| **P5** | 6 | Advanced interactions and workflow improvements | 5–9 | P3 (some P4) | D-UI-16 and D-UI-17 |
| **P6** | 7 | Final hardening | 4–6 | P4, P5 | your hands-on round and the NVDA pass |
| | | **Total, visual track** | **68–95, about 70 to 95** | | |

**Naming.** P0 is the "V0" of the first draft and of your brief; "V0.n" below are its work packages. Phases P1 to P6 replace the first draft's V1 to V7.

Track F (functional) is **not** in these totals: about 8 to 14 more days, scheduled separately ([section 3](#3-track-f-functional-enhancements-and-backend-contracts)).

```
P0 ──► P1 ──► P2 ──► P3.1 shell ──► P3.2 Dashboard ──► P3.3 Transactions ──► P3.4 Rules ──► P4 (any order) ──┐
                                                                         └──► P5 (command menu, shortcuts) ──┴──► P6
```

**Milestones.** P0 to P2 (about 13 to 20 days) fixes the audited defects, puts the checks in CI and lays the dark foundations, and is useful on its own. P0 to P3 (about 37 to 51 days) delivers the four screens people use most. Each phase ends at the gate in [acceptance-criteria.md](acceptance-criteria.md#8-phase-gate); there are no numerical scores.

### Estimate review (80–110 before, 70–95 now)

| Change | Effect on days |
|---|---|
| Light theme, theme toggle and preference storage, both-theme checks and light palette validation removed (D-UI-3) | about minus 8 to 10 |
| No upfront primitives library (was 8 to 12) and no upfront chart library phase (was 6 to 9): primitives and charts are built inside the screens that need them, so the screen estimates absorb about 60% of that work | about minus 6 to 10 net |
| Secondary screens no longer wait for a rendered mockup each | about minus 3 to 5 |
| Playwright, axe-core and visual baselines brought forward into P0 | about plus 3 to 4 |
| Four visual-approval loops (shell, Dashboard, Transactions, Rules) and Track F items moved out | about plus 2 to 3, and F moved out of the total |
| **Net** | the total drops by about 10 to 15 days, from 80–110 to 70–95 |

Not changed: the biggest uncertainty is the Transactions inspector and container-query list (8 to 10 days) and People (4 to 5), the longest template.

### Task decomposition and model routing

The phases are broken into tasks in `task-breakdown.md` (local only, D-UI-14; the tracked summary of gates and status is section 9; task IDs, files, prerequisites, acceptance, validation, escalation, rollback, owner gates), and the model and agent for each task, the escalation rules and the proposed project agents are in `model-allocation.md` (local only). Those files are the working inventory; this plan keeps the phase goals, scope and estimates and does not repeat them. P0 below is the same scope as the task inventory's P0-00 to P0-21 (the mapping is in the task breakdown, section 4). Execution needs your approval first (gate G-START: the breakdown, the agents D-OPS-1, the commit policy D-OPS-3 and the P0 start D-OPS-5).

## 3. Track F: functional enhancements and backend contracts

Kept apart from the visual work on purpose. Each is a normal change with its own tests and design and is never hidden inside a styling commit.

| # | Item | Status | Days | Why it is not visual |
|---|---|---|---|---|
| F1 | Review the shipped `credit_card_payment` rule (it contains `billpay`, which the audit's fixture saw capture an electricity bill) and the default that sends unmatched NEFT debits to `fund_transfers` | proposed | 1–2 | changes categorisation; rules parity tests apply |
| F2 | Investigate why own-account pairs in the audit's invented data were not suggested as transfers | proposed | 1–2 | matching logic; needs a fixture and a trace first |
| F3 | **Filtered transaction totals** (D-UI-6, approved as an enhancement) | semantics open (D-UI-15) | 3–5 | a new computed value and a definition of which rows count; the prototype's first draft counted a transfer as income |
| F4 | Setup form: validate length and mismatch together, per-field errors, focus the first failure | proposed, small | 0.5–1 | form behaviour with tests (`login.spec.ts`, `setup.spec.ts` assert the sequential behaviour today); can run next to P1 as its own commits |
| F5 | Rule sentence editor | **deferred** (D-UI-8) | n/a | a feature |
| F6 | Recurring: "Accept selected" with Undo | proposed | 2–4 | new action and undo semantics; suggestions must never apply themselves |
| F7 | Payee display casing | **deferred** (D-UI-7) | n/a | policy |
| F8 | Bulk selection and bulk categorise | deferred past P5 | n/a | a write path |
| F9 | Theme preference storage | **dropped** (D-UI-3) | n/a | |
| F10 | Shortcut switch in Settings (frontend `localStorage` only) | with P5 (D-UI-16) | 0.5 | |
| F11 | Mark reviewed (`R`) | **undecided** (D-UI-17) | n/a | may need a new persisted flag |

### 3.1 Which proposed features need a backend contract, a write or persistence

| Feature | New backend contract | Write | Database or persisted-state change | Note |
|---|---|---|---|---|
| Everything in P1, P2, P3, P4 (visual) | no | no | no | `frontend/src/app/models/*`, services and the `/api` proxy are unchanged |
| Category colours | no | no | **no** | a frontend table keyed by the existing category `key` |
| Inspector, command-menu search, J/K navigation, URL-state filters | no | no | no | existing endpoints; search uses the existing payee and transaction queries |
| Stacked income bar, ranked bars | no | no | no | rendered from the figures `dash-math.ts` already computes |
| Rules shown as sentences, "+n more" | no | no | no | existing `words()` |
| **F3 filtered totals** | **yes** (a totals block for the same filter, computed server-side; a paged client cannot sum rows it has not loaded) | no | no (computed) | semantics first (D-UI-15) |
| **F6 Accept selected + Undo** | probably (a batch endpoint, or N existing calls) | **yes** | **unknown**: depends on whether today's accept/decline state can be undone with existing statuses (**UNVERIFIED**) | approval first if a migration is needed |
| **F8 bulk categorise** | partly exists (bulk "similar rows" apply with a cap and Undo) | yes | no, if the manual-category lock is reused | design later |
| **F11 mark reviewed** | yes | yes | **probably yes**: `schema.sql` has no reviewed flag (grep, MEASURED) | decision first |
| Shortcut switch | no | no | no (`localStorage`, wrapped in try/catch) | |
| F1 rule content, F2 matching | no | no | no (rule file or matcher logic) | normal changes with tests |

## 4. Phases in detail

Each lists work, files, new components and libraries, days, dependencies, regression risks, acceptance, tests and rollback. Acceptance references [acceptance-criteria.md](acceptance-criteria.md) IDs.

### P0 (V0): Baseline and regression infrastructure

**Goal.** Be able to prove, from the first commit after this one, that no financial or functional behaviour changed and that responsive and accessibility defects are fixed, using one browser-test framework.

**Exact scope** (everything below, and nothing else, is V0):

| # | Work package | Files | Days |
|---|---|---|---|
| 0.1 | Add `@playwright/test` and `axe-core` to `devDependencies` of `frontend/package.json` and the lock file, versions pinned exactly (`--save-exact`); no unrelated upgrades; `npm ci` must pass; record install size and the CI time added. Verify licences with `npm view` (axe-core is MPL-2.0 from memory, to be confirmed; dev-only, nothing ships) | `frontend/package.json`, `frontend/package-lock.json` | 0.5 |
| 0.2 | **Fixture.** Reuse `frontend/e2e/server.py` (isolated server, temporary database, own profile) and seed an invented dataset **through the public API** (set the password, import invented CSV statements), as the smoke test does; nothing opens a real database. Data to include: three accounts; about 150 rows over seven months; a ₹1,35,000.00 credit; a long narration; a long payee; uncategorised, flagged and left-out rows; one own-account pair; recurring candidates; rules; one job; zero-state variants (empty app) for the first-run screens | `frontend/e2e/fixtures/*.csv`, `frontend/e2e/seed.mjs` (or Python), `frontend/e2e/server.py` extended | 1.5 |
| 0.3 | **Playwright config** under `frontend/e2e/`: dark only (no light projects), Chromium, reduced motion, a frozen clock, bundled fonts so rendering is deterministic, projects for the widths in V-1. Test files are named `*.pw.ts` so `ng test` (vitest) never picks them up; confirm `npm test` is unchanged | `frontend/e2e/playwright.config.ts`, `frontend/tsconfig*` only if needed | 1 |
| 0.4 | **Specs.** (a) `layout.pw.ts`: no horizontal overflow at the four standard widths (320, 390, 820, 1440) on every route (V-1, V-4; amended 2026-12-07 from ten widths), clipped amounts (T-1), coarse-pointer target sizes (K-8, report-only at first). (b) `a11y.pw.ts`: axe-core (WCAG 2.2 AA tags) injected and run per route at 390 and 1440, with a **known-violations file** that lists today's findings with a reason; any new violation fails. (c) `visual.pw.ts`: `toHaveScreenshot()` for twelve key screens at 390, 820 and 1440, animations off, dynamic text masked. **Known defects** (mobile Transactions columns, mobile Rules overflow, dashboard toolbar at 820, placeholder contrast, past-month bar contrast, touch targets) are recorded in `known-defects.json` and marked with Playwright's `test.fail()`, so CI stays green but a defect that is fixed makes the run fail until it is removed from the list. V1 empties the list | `frontend/e2e/*.pw.ts`, `frontend/e2e/known-defects.json`, `frontend/e2e/a11y-known.json` | 2.5 |
| 0.5 | **Static guards.** `no-literal-colour.spec.ts` (vitest): fail on a hex colour in `src/app/**/*.scss` (passes today). `scripts/contrast.mjs` + `npm run check:contrast`: parse `--ft-*` from `styles.scss`, compute the required pairs ([design-system.md](design-system.md#9-required-contrast-pairs), dark only), print a table, with today's failures in an expected-fail list. Zero dependencies | `frontend/src/app/no-literal-colour.spec.ts`, `frontend/scripts/contrast.mjs` | 1 |
| 0.6 | **CI.** A `ui-checks` job on Ubuntu next to `browser`: `npm ci`, `npm run build`, `npx playwright install --with-deps chromium` (dev-time download; D-UI-20), run Playwright, run `check:contrast`, upload report, traces and failure screenshots as artefacts. Baselines are generated and updated **only** by a manual `workflow_dispatch` run that uploads the PNGs as an artefact; nothing commits automatically (D-UI-21). Add `playwright-report/` and `test-results/` to `.gitignore` | `.github/workflows/ci.yml`, `.gitignore` | 1 |
| 0.7 | **Smoke test decision (D-UI-18).** Port `smoke.mjs` (290 lines: login redirect, CSV upload, confirm, undo, history, reload, browser errors) to a Playwright spec on the same `server.py`. If parity with its README checklist is reached inside **2 days**, delete `smoke.mjs`, the `test:e2e` script becomes `playwright test smoke`, and CI drops the old job. If not, keep both with one fixed boundary: CDP for the smoke, Playwright for everything else | `frontend/e2e/smoke.pw.ts`, `frontend/e2e/README.md`, `frontend/package.json` scripts; the local `CLAUDE.md` Commands line is updated too (git does not track that file) | 1–2 |
| 0.8 | **Baseline record.** First CI-generated baselines stored (committed under `frontend/e2e/` if D-UI-21 is approved); module README, `frontend/e2e/README.md` and CHANGELOG updated | `docs/ui-redesign/evidence/P0/` (local), READMEs, `CHANGELOG.md` | 0.5–1 |

**Total 6–9 days. Depends on.** nothing.

**Not in V0.** Any visible change; any change to `frontend/src/app/**` other than the one new spec; tokens, fonts, breakpoints; new components, folders or a layering spec; charts; Storybook; `@axe-core/playwright`; any Track F item; `@angular/aria`.

**Allowed diff.** `frontend/package.json`, `frontend/package-lock.json`, `frontend/e2e/**`, `frontend/scripts/**`, one new spec under `frontend/src/app/`, `.github/workflows/ci.yml`, `.gitignore`, READMEs, `CHANGELOG.md`. A reviewer should see no other path. (The local, untracked `CLAUDE.md` Commands line is edited alongside but is not part of any commit.)

**Regression risks.** CI time (budget: under 8 extra minutes); Playwright and vitest file collision (mitigated by `*.pw.ts` and a check that `npm test` counts the same specs plus one); flaky browsers (bounded waits, fixed clock, reduced motion, traces on first retry); supply chain (exact pins, lock file diff reviewed, no postinstall scripts expected, verified in 0.1).

**Acceptance.** CI green on a clean run; the expected-failure list names every known defect by route and width; `npm test`, `npm run build` and the smoke pass; the initial bundle size is byte-identical to before (dev dependencies only); the diff matches the allowed list.

**Rollback.** Revert the commits; nothing user-facing changed.

### P1. Critical responsive and accessibility defects

Fixes in today's visual style so they ship before any identity work. They change layout, not identity.

- **Work.** (a) `tx-list`: add `@container` rules (the container is declared but unused today), two-line rows under 640px, `min-width: 0`, an amount never narrower than its content. (b) Rules: render each rule as a card sentence under 760px using `words()`, move the raw ID into a disclosure, fix the page-level overflow. (c) Dashboard toolbar: let `.head-tools` shrink and wrap (`flex: none` suspected, READ not run). (d) Touch targets: `--ft-touch-min: 44px` under `@media (pointer: coarse)` for buttons, chips and header icons. (e) `::placeholder` token at 4.5:1 and an example. (f) Past-month bar neutral to 3:1; label the latest and highest. (g) `whole` on summary tiles only (D-UI-5). (h) `touch-action: manipulation`, `overscroll-behavior: contain` on overlays. (i) Empty dashboard: one primary import action. (j) F4 on its own commits.
- **Files.** `shared/tx-list/*`, `pages/rules/*`, `pages/dashboard/dashboard.scss`, `dash-trend.*`, `dash-kpis.html`, `shared/date-range/date-range.scss`, `app.scss`, `styles/_controls.scss`, `styles.scss`.
- **Days 4–6. Depends on** P0.
- **Regression risks.** `tx-list` is reused inside dashboard dialogs; Rules specs query the table and will need updating where markup changes; e2e selectors. Some of (a) and (b) is restyled again in P3: accept the rework, because it removes a known failure now.
- **Acceptance.** The `test.fixme` defect list is **empty**; V-1 to V-5 pass at the four standard widths; K-8 target count zero for primary controls; C-4; T-1, T-2; no amount truncated.
- **Tests.** Component specs for both layouts (text and attributes), the Playwright layout and axe specs, existing suites green.
- **Rollback.** One commit per fix; no token or contract change.

### P2. Dark-mode design foundations

**Status (2026-12-02): done on `ui/p2-design-foundations`; merge into `main` approved once CI is green.** Token tiers (primitive, semantic, legacy; legacy values frozen, `--ft-text-2` and `--ft-warn` switch when their consumers migrate), category colour module, per-sheet reduced motion, SCSS breakpoint variables and `check:contrast` for the semantic tokens are in. IBM Plex Serif 400 is adopted for hero figures and summary headings (D-UI-11); palette and category families are provisional until the Dashboard redesign (D-UI-19). Not done, by decision: `styles/base/*` split, `@layer`, rewriting existing media queries to the breakpoint variables.

- **Work.** Split `styles.scss` into a primitive and a semantic tier, **dark only**, with aliases for every old name (no component tier until a component needs one). Add the semantic names in [design-system.md](design-system.md#1-token-architecture). Replace the global reduced-motion kill with per-property rules. Add SCSS breakpoint variables. Add the category-colour table and palette module (frontend only; D-UI-19). Evaluate the display serif (D-UI-11) as a bounded task outside the app; adopt only on a pass. Optional: introduce `@layer` only if the specificity workaround in `_controls.scss` blocks P3.
- **Files.** `styles.scss`, new `styles/tokens/*`, `styles/base/*`, `charts/palette.ts` (or `shared/category-colour.ts`) with its spec, `angular.json` only if a font is added.
- **New libraries.** None.
- **Days 3–5. Depends on** P1; your approval of the palette sheet and the category colour table.
- **Regression risks.** An alias mistake changes a colour silently. A spec compares the **computed** value of each alias with the pre-change value; dark stays visually identical until a screen is redesigned (X-7).
- **Acceptance.** Baseline visual diff within threshold; `check:contrast` green for the semantic table; no hex in component SCSS; every key in `backend/categories.yaml` that is an expense category has a family or falls to Other (checked by a small script that greps the keys).
- **Rollback.** The alias layer is the boundary: revert to get the single token block back.

### P3. Shell, Dashboard, Transactions, Rules

Each surface: rendered mockup for your approval, tests first, built, your approval of the built screen. Primitives are created as the surface needs them. **Status 2026-12-05 (owner decisions after the P3 reconciliation, `p3-reconciliation.md`):** the Dashboard and Transactions were built with their pieces inside the features and `shared/`, so `ui/` and `charts/` were never created and are not planned as directories; task-breakdown P3-03 and P3-06 to P3-09 are *superseded* by those equivalents (neither completed nor accepted as written). The Overview is accepted (G-DASH-B), Transactions is implemented with G-TX-B pending, the shell is implemented with G-SHELL-M and G-SHELL-B pending owner review (both since approved, section 9), and Rules is at its mockup (P3-19). G-P2 was approved on 2026-12-05. G-P3 is not approved. The `@angular/aria` spike (P3-02) is deferred to P5 beside P5-07. **Status 2026-12-07:** see section 9 (G-SHELL-M approved; G-SHELL-B, G-TX-B and G-RULES-M pending the owner's visual review; the shell's focused review failed on focus management; P3-24 split; green CI required before further UI implementation).

| Step | Surface | Days | New pieces created here (only as needed) | Notes |
|---|---|---|---|---|
| 3.1 | **Shell**: rail, top bar with a command **button** that opens search for now, bottom tab bar with a More sheet, the skip link, route focus | 5–7 | nav semantics, `sheet` presentation on the existing `dialog-frame` | the full command menu is P5; session-warning and re-login restyle is P4; `.bare` mode (login, setup) is untouched |
| 3.2 | **Dashboard** | 7–9 | `stat`, `amount`, `callout`, `ranked-bars`, `stacked-bar`, `bar-chart`, coverage restyle, skeletons for its regions | charts sized from the container (R-2); `dash-math.ts` is not touched; donut removed (D-UI-9) |
| 3.3 | **Transactions + inspector** | 8–10 | `chip`, `badge` with word, inspector (pane at 1180px and up, dialog 760 to 1180, sheet below) on `dialog-frame` | filtered totals are **not** here (F3); list-of-buttons semantics ([design-system.md](design-system.md#59-aria-and-keyboard-patterns)) |
| 3.4 | **Rules** (+ preview, history, run progress) | 4–5 | `rule-card`, condition summary; the shared-callout decision is made at P3-21 | sentence **display** only (D-UI-8) |

- **Dependencies.** P2.
- **Regression risks.** Navigation is used by every e2e step; the auth guard and `bare` mode must keep working; specs that find elements by class break (move one component per commit); `tx-list` inside the dashboard dialog.
- **Acceptance.** Per-screen checklist ([acceptance-criteria.md](acceptance-criteria.md#9-per-screen-checklist)); mandatory criteria pass; visual baselines for these surfaces updated deliberately.
- **Rollback.** A surface is one boundary (a few commits). The old shell file stays until 3.2 is stable, then is deleted.

### P4. Remaining screens

Built autonomously from the approved design system ([screen-redesign.md](screen-redesign.md)); escalate only a significant deviation. No rendered mockup is required per screen; a before and after screenshot from invented data is the evidence.

| Step | Screen | Days | Notes |
|---|---|---|---|
| 4.1 | Accounts | 2–3 | own-name question promoted when pending |
| 4.2 | Statement import (all states, including PDF and OCR) | 4–5 | the states unreachable in the audit need invented PDFs |
| 4.3 | Recurring | 3–4 | "Accept selected" waits for F6 |
| 4.4 | Transfers | 2–3 | |
| 4.5 | People | 4–5 | the longest template |
| 4.6 | Jobs, Schedules, Import history | 3–4 | |
| 4.7 | Login, Setup, Settings and its dialogs, session-warning and re-login | 4–5 | F4 with Setup |

- **Regression risks.** Same as P3; manual-category and suggestion semantics asserted, not assumed.
- **Acceptance.** Per-screen checklist.
- **Rollback.** One screen is one boundary.

### P5. Advanced interactions and workflow improvements

- **Work.** The command menu (`Ctrl K`: go to, payees, actions) built on the dialog frame; scoped J/K/C/`/` shortcuts with a help dialog and the Settings switch (D-UI-16, F10); `g` then letter navigation; URL-state filters everywhere; adopt `@angular/aria` for the dropdown **only if the P3 spike showed a net gain**; period popover as a sheet on phone. `R` waits for D-UI-17. F3, F6 and F8 are scheduled from Track F when their decisions land, not here.
- **Days 5–9. Depends on** P3. **Gates.** D-UI-16, D-UI-17.
- **Regression risks.** Shortcuts firing in inputs; a global key handler leaking across dialogs; focus return.
- **Acceptance.** K-3 to K-7; command menu follows the combobox pattern ([design-system.md](design-system.md#59-aria-and-keyboard-patterns)); WCAG 2.1.4 satisfied.
- **Rollback.** The command menu and shortcuts are additive.

### P6. Final hardening

- **Work.** Forced-colors and `prefers-contrast` passes, a full keyboard walk-through, reduced-motion audit, a screen-reader pass (NVDA on Windows, you), performance against the 500 kB warning, README and CHANGELOG, a hands-on session with you on a real phone and desktop.
- **Days 4–6. Acceptance.** The section 8 gate holds; [section 7 of the criteria](acceptance-criteria.md#7-visual-regression-and-ci).
- **Rollback.** Tests and CSS only.

## 5. Testing and CI changes

**Division of responsibility (D-UI-18).** Playwright owns every new browser check (layout, accessibility, visual regression, and the smoke test if the port succeeds). The existing CDP infrastructure contributes what is framework-neutral: `e2e/server.py` (isolated server, temporary database, own profile) and the seeding approach, which both frameworks use. There is **one** browser-test framework after V0.7 unless the port fails, in which case the boundary is fixed: CDP for the one smoke, Playwright for everything else. No third path.

| Addition | When | Dependency | Catches |
|---|---|---|---|
| Layout check: overflow, clipped amounts, target sizes at four widths (dark) | P0 | `@playwright/test` | the audit's 589px miss |
| axe-core per route with a known-violations file | P0 | `axe-core` (direct injection) | a11y rule failures |
| Visual regression, 12 screens by 3 widths; baselines made on CI Ubuntu | P0 | `@playwright/test` | pixel drift on screens not being redesigned |
| `no-literal-colour` spec | P0 | none | token bypass |
| Contrast script | P0 | none | palette regressions |
| Alias parity spec | P2 | none | silent colour changes |
| Financial parity specs for the Dashboard, Transactions, Accounts, Recurring | with each screen | none | a displayed figure changing |
| Architecture conformance review (P3-23; replaces the layering spec, which assumed `ui/` and `charts/`) | once, before the P3 close-out | none (read of the code and a one-off import inventory) | boundary drift, circular imports, duplicated markup |
| Existing: `npm test`, `npm run build`, backend matrix, pyright | always | none | everything else |

Local Windows baselines will not match CI Ubuntu baselines; baselines are generated and updated only on CI, and local runs run the non-visual checks.

## 6. Rollback boundaries

- **Per step:** one commit; `git revert` it.
- **Per phase:** the cut points are P0's tests, P1's per-fix commits, P2's alias layer, P3's per-surface series, P4's per-screen series, P5's additive features. No tags or pushes unless you ask.
- **No data rollback is ever needed**: no migration, no stored-value change, no API change in the visual track.
- **If a phase fails its gate**, stop there. P0 to P2 are independently valuable.

## 7. Where your approval is needed

| When | Need |
|---|---|
| before V0 starts | **G-START**: approve the task breakdown and model routing, the agent definitions (D-OPS-1), the local-commit policy (D-OPS-3) and the start of P0 (D-OPS-5); D-UI-14 (docs policy) is not blocking |
| inside V0 | D-UI-18 resolved by the 2-day rule unless you object; D-UI-20 and D-UI-21 approved or changed; **G-PUSH** (D-OPS-4) to prove the CI job, because CI can only be proven by pushing a branch |
| P2 | palette sheet and category colour table (D-UI-19) |
| P3 | four rendered mockups, then four built surfaces |
| P5 | D-UI-16, D-UI-17 |
| any time | a runtime dependency, a database change, a financial-logic change, a major departure from the direction |

All decisions, with status, are in [decisions.md](decisions.md).

## 8. Blockers, security concerns and unresolved risks

**No blocker prevents V0.** Things you should know:

1. **Skill hooks and binaries (security).** `design-taste-frontend` registers a `Stop` hook that runs `gate.mjs`; `impeccable` downloads a checksummed binary (unreviewed, would run with the agent's environment and network access, and may upload critique reports); `hallmark` can rewrite settings files and call an external image API; `unslop` can read agent transcripts. **None was run or enabled.** No hook is registered in project or user settings. The skills are untracked and stay so (D-UI-13). Details: `audit-validation.md` (local only).
2. **Supply chain of two new dev dependencies.** Pin exactly, review the lock diff, confirm no install scripts, and note that CI downloads a browser at test time (D-UI-20). Nothing ships to users; the app stays local and offline.
3. **No device or user testing.** The prototypes were rendered in desktop Chrome only; touch, real fonts, safe areas and low-end performance are unverified.
4. **Four areas I could not see:** running jobs, PDF and OCR import, rules preview, session-expiry dialogs. Their states are designed from templates and need invented fixtures.
5. **Prototype deviations I know about:** C fills "Spent" with gold (the real build uses a kind token); chart text scales with the SVG `viewBox` (the real build must not, R-2); none of the prototypes shows loading or error states; they carry light variants that are now out of scope.
6. **Estimates** are unmeasured.
7. **Docs are local.** `docs/*` is git-ignored apart from `adr/` and `upgrades/`, and `CLAUDE.md` is excluded through `.git/info/exclude`; see the recommended policy in [decisions.md](decisions.md#7-documentation-version-control-policy-approved).
8. **Attribution conflict.** The session harness suggests a `Co-Authored-By` trailer; your project memory says never. I follow the memory. Nothing is committed in this task.

## 9. Gate and milestone record

The task inventory (`task-breakdown.md`) and the evidence folders are local only (D-UI-14), so this section is the tracked record of where the redesign stands. Last updated 2026-12-08. Status words, each used for one thing only: **implemented** = built and committed; **validated** = its named tests and checks passed (a task that is both is **done**); **owner approved** (also **accepted**) = the owner approved it, at a gate or by name, on a date; **conditionally approved** = the owner approved it subject to named conditions, so it is not final until they are met; **deferred** = moved to a later phase or to the backlog; **blocked** = cannot proceed, with the blocker named; **superseded** = not built as written, an equivalent exists. Nothing is called approved because later work went ahead. Pictures cited in the docs (`prototypes/`, `evidence/`) are on the owner's machine only and are not in the repository.

### Gates

| Gate | Status | Notes |
|---|---|---|
| G-START, G-COMMIT | given 2026-12-01 | one local commit per validated task, no attribution line, no push without a separate approval |
| G-P0, G-P1 | **no approval recorded** | Historical progression only: P1, P2 and P3 were worked after P0 and P1 were finished, and the P0 remediation of 2026-12-02 (`decisions.md`) shows the owner stating policy at G-P0. No tracked or local record contains an explicit approval of either gate, so neither is recorded as owner approved and none is inferred from the later work. If the owner wants them closed formally, that is a one-line decision |
| G-P2 | **approved 2026-12-05** | given provisionally 2026-12-02; palette and category families stay provisional until later screens refine them |
| G-DASH-M, G-DASH-B | approved; **Overview accepted** | `dashboard-design.md`, `dashboard-review.md`; the accepted Overview is not reopened |
| G-SHELL-M | **owner approved 2026-12-07** | Option A, decided together with G-SHELL-B |
| G-SHELL-B | **owner approved 2026-12-24** | after the owner's visual review of the seven shell pictures. Before it: owner chose to run one focused architecture review (focus management and auth guards) and waived the separate design review; approval stays subject to the owner's visual review. The first review returned **FAIL on focus management**. P3-04a (2026-12-07, owner authorised) is **implemented and validated**; its closure review found one more narrow defect, fixed and tested; a final focused review on 2026-12-08 returned **pass with two low findings, both fixed** (see below). |
| G-TX-M | approved; open items closed 2026-12-07 | U1: keep as built; an API-provided balance difference and a mark-as-checked action are future product improvements (`backlog.md`). U4: differences 2 (selection ring in the action gold) and 6 (short copy changes) accepted subject to the final visual approval; difference 7 (category dots in the picker, native select or `@angular/aria`) deferred to P5 |
| G-TX-B | **conditionally approved** (Option A, 2026-12-07) | subject to the owner's approval of the rendered screens and to Linux CI verification of the 320px fix, so not final. Windows validation of the fix passed (layout and accessibility 168, unit 2191). `4b0ab38` is on `origin/main` (seen in the local remote-tracking ref on 2026-12-07; pushed outside the agent's work). **Condition C1 (Linux CI) is open and blocked:** read-only inspection was attempted on 2026-12-07 and could not read the run, because `gh` is not installed on the machine and GitHub's public API answers 404 for the repository without a login. The workflow run, tested SHA, T-2 result and visual failures are therefore not recorded; the owner can paste the run summary or install and sign in to `gh`. Re-checked 2026-12-08: `gh` is still not installed, no stored credential was used (not authorised), and the remote read was not retried without new access. **Exact owner action:** paste the Actions run summary for the `4b0ab38` push (workflow run, tested SHA, the 320px check, any visual failure), or install `gh` and run `gh auth login`, or approve a read with a token you supply |
| G-RULES-M | **owner approved 2026-12-24** | after two rounds of spacing fixes to the mockup (`rules-design.md` section 6) |
| G-RULES-B | **owner approved 2026-12-24** | the built Rules screens (P3-20, P3-21), from the owner's review |
| G-P3 | not approved | not reached |
| G-PUSH | per push | the PR-based CI approach is approved in principle (2026-12-07); each push still needs its own request showing the outgoing commits and files. On 2026-12-07 `origin/main` contains `4b0ab38` (the 320px fix) but none of the three documentation commits of that day, which are local |

**Standing rule (amended 2026-12-07): CI must be green before any new feature implementation starts, P3-20 included.** Corrective maintenance, regression testing and defect investigation may go ahead despite the documented failures (the two Transactions visual baselines, expected until P3-24a), provided they add no new failure and weaken no check. P3-24a, with its own baseline regeneration and the owner's visual approval of both images, is what unlocks feature work.

### Owner decisions on record

- **2026-12-05 (P3 reconciliation, `p3-reconciliation.md`):** G-P2 approved; P3-03 and P3-06 to P3-09 superseded by the equivalents built inside the features and `shared/` (`ui/` and `charts/` are not planned as directories); P3-02 deferred to P5; the P3-20 dependency on P3-06 removed; P3-19 authorised; P3-23 becomes an architecture conformance review (boundaries, dependency direction, calculations apart from presentation, reuse, duplication, design tokens, API access in services, circular imports; no refactor).
- **2026-12-07:** the gate decisions above; V-1 standardised to 320, 390, 820 and 1440 (other widths only for a breakpoint-specific defect); `4b0ab38` accepted (the 320px Transactions fix, no further Transactions implementation authorised); P3-24 split into P3-24a and P3-24b; Rules decisions below; tracked documentation to carry enough to reconstruct status.

### Phase 3 by surface

| Surface | Tasks | Status |
|---|---|---|
| Shell | P3-01, P3-04, P3-04a | mockup owner approved; P3-04 implemented (`041c4ec`); P3-04a (focus fixes) implemented and validated, local commit; G-SHELL-B approved 2026-12-24 |
| Primitives | P3-02, P3-03, P3-06 to P3-09 | P3-02 deferred to P5; the rest superseded |
| Overview | P3-05, P3-10 to P3-12 | accepted (G-DASH-B, `5a23051`) |
| Transactions | P3-13 to P3-18 | built (`392a271`, `6590d3b`, `0c96e70`, 320px fix `4b0ab38`); G-TX-B pending |
| Rules | P3-19 to P3-22 | mockup delivered (`rules-design.md`); P3-19a fixed and P3-19b classified (below); G-RULES-M approved 2026-12-24; G-SHELL-B approved 2026-12-24; P3-20 and P3-21 **done** (2026-12-24), P3-22 **done**, G-RULES-B approved 2026-12-24 |
| Close-out | P3-23, P3-24a, P3-24b, P3-25 | P3-23 **done** (2026-12-24; one fix to the left-out headline, structure notes in `backlog.md`); P3-24a **done** (2026-12-15, `da499f5`, CI green); P3-24b **done** (2026-12-24, `3d2c02c`, the two Rules images accepted by the owner, CI green); P3-25 **done** (2026-12-24, findings 1 to 5 fixed, one in `backlog.md`); gate G-P3 pending |

**Shell review, 2026-12-07 (one focused Opus `architecture-reviewer` pass; findings were also checked in a browser where noted).**
- Must fix before approving G-SHELL-B: (1) the skip link: with `<base href="/">` the plain `href="#main"` reloads the app and lands on `/dashboard#main` from any other route (**reproduced in a browser**; the one existing test reads the attribute and never presses the link); (2) no route change moves focus to `main` (P3-04 required it); (3) the session warning takes focus from an open dialog or the Transactions inspector and returns it blindly.
- Notes only (in `backlog.md`): no `aria-expanded` on More; the rail tooltip vanishes when the pointer moves onto it; the profile menu uses `role="menu"` without arrow keys; focus is lost when a resize swaps rail and bottom bar; the bottom bar precedes `main` in tab order on phones; some expiry paths go to the login page and lose unsaved input; the Back button closes the re-login box.
- Verified sound: guard decisions and no redirect loops, `next` handling, nothing protected renders before the guard, bare mode, 401 handling and the re-login box, another-tab sign-out, logout, the More sheet's trap, Escape and focus return.
- Owner choices raised, decided 2026-12-07: P3-04a authorised; a session found expired by "Stay logged in" or on wake uses the re-login box and keeps the page; the phone tab order is corrected so `main` comes before the bottom bar.

**P3-04a, 2026-12-07 (implemented and validated; closure review run once).**
- Done: the skip link focuses `main` in place (a click handler; no reload, no change of address); a change of path moves focus to `main` (a query change, the first page of a visit, a login page and an open dialog do not); the session warning leaves focus with an open dialog or the transaction details (`data-focus-owner`) and gives back only what it took, and only if focus has not moved; expiry found by "Stay logged in" or on wake opens the re-login box over the unchanged page (`AuthService.holdForLogin`), and focus goes to `main` when the person is back in; the bottom bar follows `main` in the document (it is fixed to the bottom on a phone, so nothing moves); Ctrl K does nothing under a dialog.
- Checks: unit 2203 passed (109 files); Playwright `a11y` including three new keyboard tests at K-1 (real keys: skip link, page-change focus, phone tab order) and the axe audits at 390 and 1440; `layout` 143 passed. A negative control showed the new focus test fails without its fix.
- Closure review (Opus `architecture-reviewer`): **FAIL on one narrow point**, focus fell to `<body>` after a successful re-login from "Stay logged in" because the box restored focus to the removed warning button. Fixed in `relogin.ts` with a test; the other findings (tests for the Stay binding and `data-focus-owner`; Ctrl K under any dialog) were also done. The review was not run again for that narrow fix. Everything else it checked was confirmed sound.
- Trade-off, decided 2026-12-08: the session warning is not raised above modal dialogs (that would break focus containment). While a dialog is open the warning cannot be reached by keyboard (`backlog.md`), but see the final validation below.

**P3-04a final validation, 2026-12-08 (owner decisions of that day; one focused Opus `architecture-reviewer` pass over the final code).**
- Confirmed defects, each with a spec that failed before the fix: (1) over an open dialog, a re-login that left focus on the body moved it to `main`, behind the backdrop, out of the dialog (now: the dialog still open, then the transaction details, then `main`); (2) the re-login box was not `aria-modal`, so a dialog left under it stayed readable; (3) the CDK hides the page, the warning's live region included, while a dialog is open, so the earlier claim that a screen reader still hears the warning was wrong (now: it is announced through the CDK announcer with "Close this dialog first", and takes focus when the dialog closes); (4) the announcer kept the last warning line after the warning went (now cleared); (5) the re-login box closed on the Back button while the session stayed held (now `closeOnNavigation: false`).
- Ruled out with evidence: an unsaved transaction note is kept through expiry and re-login (a 401 on the note save opens the box, the typed text and "Not saved · Retry" stay, nothing is resent by itself, and Retry sends exactly one request); GETs retry once after login and writes never resend; there is no focus fight between the warning and the box on close (CDK close order checked in source); the box cannot open twice; another tab's logout dismisses it. No z-index change, no auth change, no new dependency.
- Review verdict (Opus): **PASS WITH FINDINGS**, no blocking defect; the two low findings (announcer clear, Back button) are fixed and each has a spec that fails without it (negative control). Not verifiable without a real browser and screen reader (and so not claimed): what NVDA, JAWS or VoiceOver say with `aria-hidden` plus `aria-modal`, Chrome's focus handling on the disabled Stay button, and the order of focus steps when following a row from "Show all" while the warning is up.
- Checks (tested tree: `ecc5aaa` plus the working-tree changes later committed as the closure commit; build passed with one existing budget warning, `tx-list.scss` over 5 kB): Playwright `a11y` 28, `layout` 143, `smoke` 1 (172 passed, 0 failed, 0 skipped, no `test.fixme`); unit 110 files, 2212 passed in one full run; after the last two small fixes the new specs and the re-login, warning, app and interceptor specs were re-run (4 files, 95 passed; 2 files, 33 passed). The intermittent cold-start re-login timeout did not recur. Playwright was not re-run after the last two small fixes, which change no layout or markup.
- The shell pictures in the owner pack show no visual change from P3-04a and were not retaken.

### Rules (P3-19 to P3-22): decisions of 2026-12-07

- Approved: the three UI-only additions (the "How a transaction gets its category" panel, the Apply confirmation, the order hint with a remainder row); the button renamed from "Run rules" to "Preview a run".
- Deferred to Track F, in this priority: transactions in the preview, per-rule match counts, rule overlap. None is in P3-20 or P3-21. Reordering is deferred. The shared callout is decided at P3-21 and not built earlier.
- **P3-19a, 2026-12-07: confirmed, frontend only, fixed.** In `condition.ts`, `asWords` treated an `all` group of two or more same-field, same-operator word tests as a row of words, and a row of words means "any", so opening the rule in the editor and saving without a change wrote `any` (and the Rules table described it as "X, Y"). It also hit nested groups and the inside of `not`. The fix lets only an `any` group read as words. Backend serialisation, storage and the `categories.yaml` loader were round-tripped (PUT, GET, unchanged PUT, GET: same checksum and revision) and are not at fault; the shipped rules are not affected (`any` keywords; `salary` is an `all` over different fields). Regression tests: frontend `condition.spec` and `rule-form.spec` (both failed before the fix), backend API and repo round trips. **Impact on existing rules:** a rule built in the editor, opened and saved before this fix may have become `any`; the data cannot show a flip by itself, since it looks like a deliberate "any of these words". Check with `python -m app.tools.rules_export --out <new file>` (read-only) and compare each `any` rule against an older version (`--version N`); to repair one, open it, set the group to "all of" and save. No stored rule or record was touched.
- **P3-19b, 2026-12-07: classified as rule content (a configuration issue); the engine is correct.** `billpay` is the bank's generic bill-payment word, `credit_card_payment` is listed before `bills_utilities`, and the first listed rule wins, so BILLPAY rows for utilities, broadband and water land in the card-bill category. Both engines gave identical results on invented rows. Matching is by whole word, case-insensitive. Three tests record the behaviour (`test_billpay_classification.py`, its own small category set). **Correction, 2026-12-08 (superseded 2026-12-15):** `billpay` was replaced by `card billpay`, `billpay card` and `billpay cc`. **Reversed 2026-12-15 (owner decision, option a):** the bare keyword is back in `credit_card_payment` (`40a1c55`), because the real data had 8 billpay rows, all card bills, and no utility bill, and the three narrower phrases matched none of them. `test_billpay_shipped_rules.py` now asserts the bare keyword through both engines (legacy and compiled); manual categories are not overwritten (existing `test_rules_apply.py` and `test_rules_engine.py` cases). The file is read only when no ruleset is active, so existing installations are unchanged. The one remaining risk, a utility bill with the word `billpay`, is in `backlog.md`.
- **Rule integrity audit, 2026-12-08 (read-only): no `all` to `any` corruption found** in the two stored versions; one ambiguous edit (`dividend`) is recorded for the owner. Findings and the proposed repair are in `p3-reconciliation.md` section 12. Nothing was repaired, published or recategorised.

### Critical path

1. Owner visual review of the shortlist (G-SHELL-B, G-TX-B, G-RULES-M). P3-04a (with its 2026-12-08 closure), P3-19a and P3-19b (with the shipped-file correction) are done and committed locally.
2. Read and record the Linux CI result for `4b0ab38`, already on `origin/main`: the 320px check must pass (condition C1 of G-TX-B). Blocked: it could not be read from here (above). The local commits still need a push approval, by PR.
3. P3-24a: **done 2026-12-15.** Baselines regenerated on CI (run 49510869933), the owner accepted the three changed images (transactions @390 and @1440, recurring @390), committed in `da499f5`; CI run 49515197485 is green (186 passed). This unlocks feature work under the standing rule.
4. G-SHELL-B: **approved 2026-12-24.**
5. P3-20, P3-21, P3-22 (Rules), P3-23 (conformance review), P3-24b (remaining baselines), P3-25, G-P3.

G-TX-B does not wait for CI and CI does not wait for a later gate: the CI check is a test of a code fix, recorded as a condition. If it fails on Linux, only the CSS fix reopens.

### Readiness, 2026-12-08

- **Backend regression, 2026-12-08:** `tests/api`, `repo`, `core`, `tools` and `importers` in one run, with the corrected `categories.yaml` in the tree: 4481 passed, 2 skipped, 0 failed (26 min). The earlier interrupted run was discarded, not counted. `tests/fuzz` and `tests/real` were not run. Tested tree: HEAD `965ce51` plus the billpay change, committed next.

- **P3-20 (Rules, feature work): done 2026-12-24** (rule card, explainer panel, "Preview a run"). The CI Rules visual baselines are now stale and are regenerated on CI after a push. Before it: CI has been green since 2026-12-15 (run 49515197485), the two rule-correctness items (P3-19a, P3-19b) are done, and G-RULES-M and G-SHELL-B were approved on 2026-12-24.
- **P3-24a (baseline regeneration): done, 2026-12-15.** Before the baselines, the owner decided billpay option (a) (`40a1c55`, bare keyword restored), so the Rules baselines needed no change. The `ui-baselines` run 49510869933 gave 12 images; three differed from the committed ones (transactions @390 and @1440, stale since `af64f44`; recurring @390, from `66f386b`) and the owner accepted all three after looking at every image; only those three were committed (`da499f5`). CI run 49515197485 on `da499f5`: all jobs passed, `ui-checks` 186 passed, 0 failed. This item was written when it was not started; the standing rule's condition (green CI) is now met.
- **G-SHELL-B:** owner approved 2026-12-24. **G-TX-B** stays conditionally approved (G-RULES-M was approved later, 2026-12-24). No gate was marked owner approved by this work.
- **2026-12-24:** the owner accepted the phase 3 change to `dash-math.ts` (the D-DASH decisions) as an exception to F-7 and step 3.2.
- **Owner decisions still open:** visual approval of the Transactions shortlist (G-TX-B); whether `dividend` was meant as "either" (`p3-reconciliation.md` section 12).

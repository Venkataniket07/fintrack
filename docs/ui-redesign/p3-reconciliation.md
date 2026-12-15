# P3 reconciliation and recovery plan

> **Update 2026-12-07.** Later owner decisions supersede the gate status in this report: G-SHELL-M approved; G-SHELL-B, G-TX-B and G-RULES-M are decided in principle but not approved (see `implementation-plan.md` section 9, the tracked gate and milestone record); P3-24 is split into P3-24a and P3-24b; P3-19a and P3-19b are added before P3-20; V-1 is four widths. The 2026-12-05 update below stays as written.
>
> **Update 2026-12-05 (owner decisions after this report).** G-P2 is approved. P3-03 and P3-06 to P3-09 are **superseded** by the existing implementations (not completed, not accepted as written). P3-02 is **deferred** to P5 beside P5-07. P3-20 no longer depends on P3-06. P3-19 was authorised and is now **delivered, awaiting G-RULES-M** (`rules-design.md`). P3-23 is **not dropped**: it becomes a lightweight architecture conformance review (P3-23). G-SHELL-M, G-SHELL-B and G-TX-B remain **pending owner review** (evidence in `p3-owner-review.md`). G-P3 is not approved. `task-breakdown.md`, `implementation-plan.md` and `frontend-architecture.md` are updated to match. The sections below are the report as first written; where a recommendation was changed (dropping P3-23), the update above wins. Status words: *accepted* = owner approved at a gate; *done* = built and its own acceptance met; *superseded* = an equivalent exists; *deferred* = moved to a later phase; *implemented* = built, owner review pending.

2026-12-05. Documentation only: no application code, mockup, commit, push or merge. Evidence was read from `task-breakdown.md`, `acceptance-criteria.md`, `frontend-architecture.md`, the design notes (`dashboard-review.md`, `transactions-design.md`, `implementation-plan.md`), local git history (`git log`, commit bodies), the code layout under `frontend/src/app`, and recorded results (not re-run). Approval is accepted only where an owner statement is written down; a merged PR, a green test or an implementation report is not treated as approval.

## 1. Summary

- **25 tasks:** 9 complete and accepted, 3 implemented and awaiting acceptance, 5 superseded by equivalent implementations, 2 not implemented, 6 blocked by dependencies.
- **Genuine implementation gaps:** the Rules surface (P3-19 to P3-22), Transactions baselines (P3-24), the milestone review (P3-25), and the `@angular/aria` spike (P3-02, off the critical path).
- **Documentation discrepancies:** most "pending" rows in P3-01 to P3-09 describe work that was done another way; `frontend-architecture.md` still describes `ui/` and `charts/`. One status corrected here (P3-13).
- **Primitives:** the plan's own rule is "primitives are created by the first step that needs them" (task-breakdown, P3 section intro). The Dashboard and Transactions each built what they needed inside their own features, and the owner accepted the Overview that way. Creating `ui/` and `charts/` now would mean moving accepted code. Recommendation: supersede, extract only on a real second use.
- **P3-19 can proceed independently.** A mockup draws from the built tokens and needs no shared component.

## 2. Acceptance gates as recorded

| Gate | Status | Evidence |
|---|---|---|
| G-START, G-COMMIT | given 2026-12-01 | `decisions.md` D-OPS-1 to D-OPS-5 |
| G-P0, G-P1 | **no approval recorded** (corrected 2026-12-07) | later phases went ahead, which is not an approval; see `implementation-plan.md` section 9 |
| **G-P2** | **approved 2026-12-05** (was given provisionally 2026-12-02) | `implementation-plan.md` (P2 status 2026-12-02: merge approved once CI green; palette and category families provisional until the Dashboard); owner's approval of the serif, palette and legacy-token plan is in project memory (2026-12-02); PR #6 merged (`a7a6713`). The gate table has no line saying so; add one |
| **G-SHELL-M** | **not recorded** | `dashboard-design.md` and `transactions-design.md` call it "the approved shell", but both are assistant-written; no dated owner statement found. Prototype exists (`prototypes/shell/`) |
| **G-SHELL-B** | **not recorded** | built in `041c4ec`; the owner approved the Overview "inside" it at `5a23051`, and the CI baselines of all twelve screens were reviewed against the shell (`dashboard-review.md` section 11). That is not an approval of the shell itself |
| **G-DASH-M** | **given** | `dashboard-review.md`: "The mockups were approved with the corrections below" |
| **G-DASH-B** | **given** | `dashboard-review.md` section 11: owner approved the Overview at `5a23051`; phase gate passed, baselines `af64f44`, `ui-checks` green |
| **G-TX-M** | **given** | `transactions-design.md`: status approved, per-item approvals, owner's correction list; built as `392a271` |
| **G-TX-B** | **not recorded** | review done, findings fixed and merged (PRs #7, #8), but no owner approval of the rendered screens. Retained as awaiting acceptance |
| G-RULES-M, G-RULES-B | not reached | no Rules mockup exists (`prototypes/` has none) |
| G-P3 | not given | needs P3-18, P3-22, P3-24, P3-25 |

## 3. Task status matrix

Classes: **A** complete and accepted; **B** implemented, awaiting acceptance; **C** partially implemented; **D** not implemented; **E** superseded by an equivalent implementation; **F** blocked by dependencies.

| Task | What | Class | Evidence | Note |
|---|---|---|---|---|
| P3-01 | Shell mockup | **B** | `prototypes/shell/build.mjs` and PNGs | G-SHELL-M has no dated owner record |
| P3-02 | `@angular/aria` spike | **deferred to P5** (was D) | no `@angular/aria` in `package.json`; no spike report in `evidence/` | nothing in P3 or P4 depends on it; it feeds only conditional P5-07 |
| P3-03 | `ui/` and sheet presentation of `dialog-frame` | **E** | `shared/dialog-frame.ts` already turns the panel into a bottom sheet under 640px (`ft-sheet`); `nav-sheet.ts` is the shell's sheet; the Transactions inspector has its own sheet | `ui/` was never created; nothing needed it |
| P3-04 | Build the shell | **B** | `041c4ec`; `app.spec.ts` rewritten; baselines `af64f44`; shell tests in the recorded suites | row requires `architecture-reviewer` and `design-reviewer` verdicts recorded: none found; G-SHELL-B not recorded |
| P3-05 | Dashboard mockup | **A** | `dashboard-review.md` (mockups approved with corrections) | row still says pending |
| P3-06 | Primitives `amount`, `stat`, `callout`, skeleton, `state-panel` | **E** (partly) | `amount`: `shared/money.ts` + `shared/inr.ts` (`formatInr`, `whole`); `state-panel`: `empty-state.ts` + `load-failure.ts`; skeleton: global `.skeleton` in `styles/_controls.scss` plus `tx-list.scss`; `stat`: tiles inside `dash-kpis` (Dashboard-private); `callout`: no shared component, local `.note`-style rules in 9 stylesheets | the only real gap is a shared callout (see section 4) |
| P3-07 | Chart layout functions | **E** | `dash-trend.ts` (layout, ticks, label rules and `ResizeObserver` inside the component, with `dash-trend.spec.ts`); `dash-math.ts` pure helpers (`trendWindow`, `trendMonths`) | layout is not a separate pure function; unverified against R-2 beyond the accepted 320 to 1440 renders |
| P3-08 | `ranked-bars`, `stacked-bar` | **E** | `dash-categories.ts` (ranked, shares, spec: shares add to 100 within rounding), `splitOf` in `dash-math.ts` and `DashHero` (income allocation) | accepted with the Overview |
| P3-09 | `bar-chart` sized from its container | **E** | `DashTrend` uses `ResizeObserver`; accepted with the Overview | |
| P3-10 | Assemble the Dashboard | **A** | `4deeb86`, `305044c`, `5a23051`; approval recorded | built without P3-06/08/09 as written |
| P3-11 | Dashboard states | **A** | same commits; per-card failure and refresh states in `dashboard-review.md` | |
| P3-12 | Dashboard built review | **A** | G-DASH-B at `5a23051`; phase gate passed (`ea3225c`, `6d07e18`, `af64f44`) | |
| P3-13 | Transactions mockup | **A** | `transactions-design.md` | **status corrected in `task-breakdown.md` in this pass** |
| P3-14 | chip, badge, filters | **A** | done; built in `pages/transactions/*` and global `chip` in `_controls.scss`, not `app/ui/*` | file location differs from the row |
| P3-15 | tx-list styling and semantics | **A** | done; `shared/tx-list/*` | |
| P3-16 | Inspector (pane, dialog, sheet) | **A** | done; `architecture-reviewer` verdict (pass with findings, fixed) and closure review in `transactions-design.md` | |
| P3-17 | Assemble Transactions | **A** | `392a271`, `6590d3b`, `0c96e70`; unit 2191 passing, browser checks at five widths (recorded, not re-run) | |
| P3-18 | Transactions built review | **B** | review, fixes and merge done | owner approval of the rendered screens not recorded |
| P3-19 | Rules mockup | **delivered, awaiting G-RULES-M** (was D) | nothing under `prototypes/`; Rules page last changed before the redesign | dependencies met (G-P2 given); **eligible** |
| P3-20 | `rule-card` and condition summary | **F** | needs G-RULES-M and G-SHELL-B (and P3-06 as written) | G-SHELL-B is also unrecorded |
| P3-21 | Restyle Rules, preview, history, run progress | **F** | needs P3-20 | |
| P3-22 | Rules built review | **F** | needs P3-21; gate G-RULES-B | |
| P3-23 | Layering spec, now an architecture conformance review | **F** (changed 2026-12-05) | now needs P3-12, P3-18, P3-21; `frontend-architecture.md` says it applies "once `ui/` and `charts/` exist" | the premise no longer holds (section 4) |
| P3-24 | Close-out: baselines | **F** | needs P3-12 (done), P3-18, P3-22, P3-23. Shell and Overview baselines are current (`af64f44`); Transactions baselines are stale and CI-only | |
| P3-25 | Milestone architecture review | **F** | needs P3-24 | gate G-P3 |

## 4. Missing primitives

**What exists elsewhere (checked in the code):**

| Planned | Equivalent | Where |
|---|---|---|
| `ui/` + sheet | `ft-sheet` bottom-sheet presentation of every dialog under 640px | `shared/dialog-frame.ts`, global styles |
| `amount` | `Money`, `formatInr`, `whole` | `shared/money.ts`, `shared/inr.ts`, `pages/dashboard/dash-money.ts` |
| `state-panel` | `EmptyState`, `LoadFailure` | `shared/` |
| skeleton | `.skeleton` | `styles/_controls.scss`, `shared/tx-list/tx-list.scss` |
| `stat` | KPI tiles | `pages/dashboard/dash-kpis.*` (private) |
| `callout` | none shared; local note styles | 9 stylesheets (`accounts`, `own-payees`, `auth-form`, `rule-dialog`, `session-limits`, `possible-misses`, `relogin-dialog`, `tx-detail`, `_controls`) |
| `ranked-bars`, `stacked-bar`, `bar-chart`, chart layout | Dashboard components | `dash-categories`, `dash-hero`, `dash-trend`, `dash-math` |
| score meter | `ScoreFill` | `shared/score-fill.ts` |
| chips and badges | global `chip`, `Badge` | `styles/_controls.scss`, `shared/badge.ts` |

**Duplication:** small. Skeleton is defined twice, chip rules three times (global, Transactions, `rules/condition-group.scss`), and note-style boxes are repeated across nine stylesheets (whether they are identical was not compared). Charts exist only in the Dashboard, so there is nothing to deduplicate.

**Which remaining screens need which:**
- Rules (P3-20, P3-21): sentence cards, status line, a callout for draft and run states, a determinate progress bar. None needs a chart.
- Recurring (P4-04): the existing chips, badge, `ScoreFill`, `Money`, plus disclosures.
- Accounts (P4-01): a coverage bar. `dash-coverage` already draws one; reuse only if the Accounts mockup asks for the same.
- Jobs, People, Transfers (P4): progress, tables as cards, notes. The only repeated piece is the callout.

**Cost of introducing shared primitives now:** moving `dash-*` and the Transactions parts into `ui/` and `charts/` would change files the owner already accepted (Overview at `5a23051`), reset that acceptance, and make the `af64f44` baselines suspect. It buys no feature.

**Is the original task still needed?** No for `ui/` and `charts/` as directories. Needed in substance: a shared callout and, if wanted, a single skeleton. Neither blocks a mockup.

**Smallest sustainable correction:**
1. Supersede P3-03, P3-06, P3-07, P3-08, P3-09 in the task breakdown and record the equivalents above. Amend `frontend-architecture.md` sections on `ui/`, `charts/` and layering to say they were built inside the features and are not planned as directories.
2. Do not create `ui/` or `charts/`. Extract a shared piece only when a third screen needs the same markup, in the commit of that screen.
3. Decide the callout at P3-21 (Rules is the first screen that needs a status and draft callout): build it local to `pages/rules/`, or extract one shared `callout` there if its markup matches the existing notes. That is a single decision, not a task.
4. P3-23 (layering spec): *recommended dropping; the owner instead changed it (2026-12-05) to a lightweight architecture conformance review* of boundaries, dependency direction, calculations apart from presentation, reuse, duplication, token use, API access and circular imports, with no `ui/` or `charts/` and no refactor.
5. P3-02 (`@angular/aria` spike): move to P5 beside P5-07, its only consumer.

## 5. Dependency discrepancies

| Row | As written | Reality |
|---|---|---|
| P3-10 | needs P3-06, P3-08, P3-09, G-SHELL-B | built without them; accepted |
| P3-14 | needs P3-06, P3-02 verdict | built without; the spike was never run |
| P3-16 | needs P3-03, G-SHELL-B | built without P3-03; G-SHELL-B not recorded |
| P3-20 | needs P3-06, G-SHELL-B, G-RULES-M | drop P3-06; G-SHELL-B must be recorded or waived by the owner |
| P3-23, P3-24 | need P3-08 / P3-23 | follow the supersede and drop decisions |
| P3-04 | needs `architecture-reviewer` and `design-reviewer` verdicts recorded | none found in the docs |
| Gate table | G-SHELL-B gates P3-10, P3-16, P3-20 | all three proceeded; the gate is effectively unwritten |

## 6. Missing owner approvals

1. **G-SHELL-M and G-SHELL-B:** record, or review the rendered shell once (renders exist: `prototypes/shell/built-*.png`).
2. **G-TX-B:** approve or reject the rendered Transactions screens (`evidence/P3-tx-built/`, `evidence/P3-tx-related/`).
3. **G-P2:** add the line to the gate table (given provisionally 2026-12-02).
4. G-RULES-M, G-RULES-B, G-P3: not yet due.

## 7. Genuine gaps against documentation discrepancies

**Genuine implementation or evidence gaps**
- Rules mockup, build and built review (P3-19 to P3-22).
- Transactions visual baselines (CI-only; stale by design); Rules baselines later (P3-24).
- Milestone review P3-25 (and the shell's two reviewer verdicts, if the owner wants P3-04's own acceptance line honoured).
- P3-02 spike (deferrable).

**Documentation discrepancies**
- Rows P3-01, P3-03 to P3-09 and P3-05 read "pending"; P3-13 corrected.
- `frontend-architecture.md` describes `ui/`, `charts/`, the layering spec and the "Refactor: move to `ui/`" table as plan.
- Gate table lacks the G-P2 line.
- File locations in P3-14 (`app/ui/*`) differ from what was built.

## 8. Recommended execution order

1. Owner: approvals in section 6 and decisions in section 9 (one message; none blocks step 2).
2. **P3-19 Rules mockup** now: it needs only the built tokens and the shell CSS, not any primitive. Mockup states: rule cards as sentences, status line, draft and run states, preview and history, at 390, 820 and 1440; self-check; then G-RULES-M.
3. Apply the task-breakdown changes (section 10) after the owner answers; this is documentation only.
4. P3-20 and P3-21 (Rules build) after G-RULES-M, with the callout decision (section 4, item 3).
5. P3-22 Rules built review (G-RULES-B).
6. P3-24: run the affected suites and regenerate baselines on CI for Transactions and Rules (G-PUSH, a separate owner approval each time).
7. P3-25 milestone review, then G-P3. P4-04 (Recurring) starts only then.

## 9. Decisions for the owner

1. Approve, or ask to review, G-SHELL-M and G-SHELL-B (section 6).
2. Approve or reject the rendered Transactions screens (G-TX-B).
3. Supersede P3-03, P3-06 to P3-09 and amend `frontend-architecture.md` as in section 4. Recommended.
4. ~~Drop P3-23~~ Decided: revise it into a conformance review.
5. Move P3-02 to P5 beside P5-07. Recommended.
6. Start P3-19 now. Recommended; it does not depend on 1 to 5.

## 10. Proposed changes to `task-breakdown.md` (not applied, except P3-13)

| Row | Change |
|---|---|
| P3-13 | **applied:** done, G-TX-M approved |
| P3-05 | done (G-DASH-M approved, `dashboard-review.md`) |
| P3-01 | "built; G-SHELL-M record pending owner" |
| P3-04 | "built `041c4ec`; G-SHELL-B pending owner; reviewer verdicts not recorded" |
| P3-02 | move to P5 (before P5-07) |
| P3-03, P3-06, P3-07, P3-08, P3-09 | "superseded: built inside the Dashboard and shared components" with the equivalents of section 4 |
| P3-14 | files: `pages/transactions/*`, global `chip` |
| P3-20 | drop the P3-06 dependency |
| P3-23 | dropped (owner decision) |
| P3-24 | dependencies: P3-12, P3-18, P3-22 |
| Gate table | add G-P2 given provisionally 2026-12-02; G-SHELL-M/B and G-TX-B as pending owner |

## 11. Not verified

- Whether the nine note-style boxes are identical enough to share one component.
- R-2 (chart text not in viewBox units) for `DashTrend`: accepted through renders, not re-checked in code.
- The shell's own reviewer verdicts: absent from the docs, not searched in commit history beyond bodies.
- No tests were re-run; counts are the recorded ones.

## 12. Rule integrity audit, 2026-12-08 (read-only; nothing repaired, published or recategorised)

Owner decision 2026-12-08: audit the stored rule revisions for `all` to `any` conversions caused by the editor fault fixed in P3-19a. Method: the database was opened read-only (`mode=ro`, the repo's `open_read_only`, which also refuses an out-of-date schema) and only the ruleset tables were read; every version was compared with its parent, rule by rule and node by node. `python -m app.tools.rules_export` was not used, because it opens the file through `connect()`, which can migrate it. Only the structure was examined and recorded (operators, fields, counts); no rule text is in this document. No transaction was read.

| Finding | Class | Detail |
|---|---|---|
| Two stored versions: v1 (retired, 2026-12-02) and v2 (active, 2026-12-03), each 27 rules, both from user edits | scope | A draft edited and discarded leaves no history, so a flip that never reached a saved version cannot be seen |
| No `all` to `any` (or `any` to `all`) change between v1 and v2, at any depth, inside or outside `not` | **no corruption found** | The P3-19a signature is absent from the stored history |
| `groceries` and `food_dining` gained narration words in v2, inside the existing `any` (one as a nested `any`) | intentional-looking | A nested `any` in an `any` means the same as a flat one; the rule was widened, not flipped |
| `dividend` gained a second `any` (narration words) beside the subject words, inside the `all` | **ambiguous** | The rule now needs a subject word and a narration word. That narrows it, the opposite direction of the P3-19a fault, so it may be deliberate; if the intent was "either", the group should be inside the existing `any` |
| `groceries` has an `any` mixing subject and narration tests | intentional-looking | Mixed fields in an `any` are valid and expected for "this word in either place" |

Not determined: a rule that was already `any` before the editor fault cannot be told apart from one flipped by it, since both look like a deliberate list of words; the data alone cannot settle that.

Affected transactions: not identified. That needs transaction rows from the real database, which was not authorised. A safe way, if wanted: a rules preview in the app (it changes nothing until applied) after the owner has looked at `dividend`.

Proposed repair, for the owner to decide: none for corruption (none found). For `dividend`: if "either" was meant, move the narration words into the subject `any` and publish a new version; otherwise leave it. No repair, publish or recategorisation was done.

## 13. Rule validation and integration readiness, 2026-12-15 (read-only; nothing imported, published, applied or recategorised)

Owner authorised a narrow read of the transaction table on 2026-12-15. Method: `open_read_only` (`mode=ro`, `query_only`), 2,768 rows, run through the legacy engine with the `categories.yaml` before and after `b9c1ca4`, and through the compiled rulesets v1 and v2. Only counts and digit-masked patterns were taken; no narration, amount, date or number is recorded here.

**BILLPAY (P3-19b).** 8 rows contain `billpay`; the three new phrases (`card billpay`, `billpay card`, `billpay cc`) match **0** rows. All 8 are stored as `credit_card_payment`, and the old keyword and rulesets v1 and v2 give the same.

| Pattern (digits masked) | Rows | Old yaml | Shipped yaml (`b9c1ca4`) |
|---|---|---|---|
| `IB BILLPAY DR-<bank code + digits>-<card number, masked>` | 7 | credit card bill | none (false negative) |
| `UPI-<app> <issuer> CC BILLPAY-<ref>` | 1 | credit card bill | none (false negative) |

- Over all 2,768 rows the old and the shipped yaml differ on exactly these 8, all in the same direction. There are **0** utility bills (electricity, broadband, water) with `billpay` in this data, so the false positive that motivated the change is not seen here. The risk stays real in principle, since the category is listed before `bills_utilities`.
- The active ruleset v2 still holds the old keyword, so nothing stored changes. The shipped yaml matters on a fresh seed or a yaml import.
- A keyword cannot express the 7-row pattern: the bank code is followed by digits, so a phrase such as `billpay dr <bank>` fails on the whole-word match. The rules DSL can: `contains_substr` on `narration` with `billpay dr <bank>` matched exactly those 7 rows and no other row; `cc billpay` as a keyword matches the 8th and nothing else. Both need a draft and a publish by the owner.
- **Recommendation (owner decision):** do not rely on the three shipped phrases. Either (a) restore the bare keyword in `categories.yaml` until the data shows a utility `billpay`, or (b) keep the narrower yaml, add `cc billpay`, and in the ruleset add a `contains_substr` rule for the 7-row pattern. Neither is applied; the yaml and the tests are unchanged.

Owner decision 2026-12-15: option (a). The bare `billpay` keyword is back in `credit_card_payment` and `test_billpay_shipped_rules.py` now asserts it; the Rules page text returns to the pre-`b9c1ca4` wording, so the Rules baselines are made once (P3-24a).

**Dividend rule, v1 against v2.** Both are `all[ direction = credit, any[ subject has the whole word dividend | div | achcr ] ]`. v2 adds a third item to the `all`: `any[ narration has the whole word dividend | div | achcr ]`.

| Version | Meaning | Rows matched |
|---|---|---|
| v1 | credit, and a dividend word in the subject | 67 |
| v2 | credit, a dividend word in the subject **and** in the narration | 67 |
| "either" (the two `any` groups merged into one) | credit, and a dividend word in the subject or in the narration | 67 |

- No row matches one version only; all 67 are stored `dividend` by rule, and v1 and v2 give the same category on every one. No credit row with a dividend word anywhere is missed. The subject is the counterparty on a bank rail and the whole narration otherwise, so on this data the second group never excludes anything; it only could on a row whose subject has the word but whose narration does not.
- **Recommendation:** `all` (direction and subject words) stays correct: it is the stricter reading, and merging into `any` would broaden the rule with no row to justify it. The extra narration group in v2 is redundant on this data and harmless. If the owner wants the rule simple, publish v1's shape. No change is needed for correctness. This settles the "ambiguous" row in section 12.

**Integration status.**
- 11 local commits ahead of `origin/main` (`4b0ab38`): 34 files, +1,463 −84: docs (design records), the shell focus fixes (P3-04a), the editor `all` to `any` fix (P3-19a), the yaml and tests (P3-19b). No README, palette, database, credential, spreadsheet or statement file; no secret or personal number in any added line; the one long digit run in the tests is an invented reference already on `main`.
- CI read 2026-12-15 (`gh` signed in). **`4b0ab38`**, run 47783172703: every job passed except `ui-checks` (181 passed, 2 failed); `[T-2] /transactions @320` and `@390` passed on Linux, so condition C1 of G-TX-B is met; the 2 failures are `visual` `transactions @390` and `@1440` (stale baselines). **`66f386b`** (push of 2026-12-15), run 49486802069: backend (both OS), frontend (both OS) and browser passed; `ui-checks` 181 passed, 5 failed, all `visual`: `transactions @390` and `@1440` (same pixel counts as before, still the stale baselines), and three new: `rules @390` (3,011 px), `rules @1440` (11,473 px), `recurring @390` (3,501 px). The new ones are intended effects, seen in the diff images: Rules shows the longer `credit_card_payment` keyword text from `b9c1ca4`, which adds a wrapped line and moves the rows below; Recurring shows the wider chip gaps and the wrapped buttons of `66f386b`. Their baselines need the same regeneration as Transactions (P3-24a, after the owner's look at each image); nothing was regenerated.
- `ci.yml` runs on `pull_request` and checks out the merge result: backend tests (Windows and Linux) and pyright; frontend unit tests and build (both); the Chrome smoke; on Ubuntu 24.04 the contrast check and every Playwright project (harness, layout, a11y, smoke, and `visual` because CI is set). The shell fixes in `57ae1ea` and `965ce51` are exercised there for the first time in a browser. Expected red on that run: `visual` `transactions @390` and `@1440` (stale baselines, P3-24a).

# Owner review pack: G-SHELL-M, G-SHELL-B, G-TX-B

2026-12-05. Written for the owner. This pack prepares your review; it approves nothing. No approval of any of the three gates is recorded in the docs or in project memory, and none is inferred from the merged PRs, the tests or the review reports. Facts below were gathered read-only (an inventory of docs, commits and screenshots) and, for the fresh built screenshots, from a scratch server with invented data. Nothing was added to the Overview, which stays accepted (G-DASH-B).

**What to do.** For each gate, look at the pictures listed, read the criteria table, then answer approve, approve with corrections, or reject. Section 4 lists what is still missing and could be done first if you want it.

**Evidence age.** The screenshots that already existed predate later commits (details per gate). Where that matters, fresh ones were taken from the built app at `893bb2b` and are in `evidence/P3-owner-review/` (see its `README.md` for the exact list, build time and anything that could not be captured). The old ones are listed beside them for comparison.

## 1. G-SHELL-M: the shell mockup (P3-01)

**You approve:** the look and structure of the shell: a 64px icon rail from 760px, a top bar with a search box (Ctrl K), Import statement and the account menu, a bottom bar and a More sheet on phones.

| Picture | Where | Size | Note |
|---|---|---|---|
| Mockup 390, 390 with More sheet, 820, 1440, 1440 with tooltip | `prototypes/shell/shell-*.png` | 390x844, 820x1000, 1440x900 | made 2026-12-02 15:50 |

| Criterion (`acceptance-criteria.md`) | Evidence |
|---|---|
| P3-01: "Rendered and screenshotted; self-checked at the three widths" | the five PNGs above, made by `prototypes/shell/build.mjs`; the three-width self-check is not recorded anywhere I could find and was not re-run |
| D-UI-1: direction C with A's data rules and B's phone patterns | rail, top bar and workspace from C; bottom bar and sheet from B |

**Defects found and resolved at the mockup:** none recorded.
**Reviewer verdicts:** none required for the mockup.
**Limitations:** the full command menu is P5; session-warning and re-login restyle are P4; `.bare` mode (login, setup) is untouched. The top bar's search says "Search or jump to…" (`transactions-design.md` U2, still an open choice).

## 2. G-SHELL-B: the built shell (P3-04, built in `041c4ec`)

**You approve:** the built shell as it renders. Your approval of the Overview "inside" it (`5a23051`) is not an approval of the shell itself.

| Picture | Where | Size | Note |
|---|---|---|---|
| Built 390, 390 with More, 820, 1440, 1440 tooltip | `prototypes/shell/built-*.png` | as mockup, but the tooltip shot is 700x420 | made 16:12 to 16:13 on 2026-12-02, about a minute before the commit |
| **Fresh** built 1440, 820, 390, 320; More sheet at 390; tooltip at 1440; skip link focused; focus ring in the bottom bar and the top bar at 390 | `evidence/P3-owner-review/shell/` (9 PNG) | 1440x900, 820x1100, 390x844, 320x844 | taken from `893bb2b` on 2026-12-05, page behind is Transactions. Measured in the browser: no horizontal overflow at any of the four widths; rail items 44x44; bottom-bar tabs 97.5x63 at 390 and 80x63 at 320; More sheet takes focus on its first link and Escape returns it to More; Tab from load reaches the skip link first (16,16, 185x40) |
| The Overview inside the shell at 1440 and 390 | `dashboard-review.md` section 11 and `prototypes/dashboard/built/` | | accepted at G-DASH-B; shows the shell in use |

| Criterion | Evidence |
|---|---|
| P3-04: "Every route reachable by keyboard and touch" | `app.spec.ts` has 46 tests: the rail, the bottom bar with a More dialog, the More sheet (opens, closes on Escape and returns focus to its button, closes when a page is chosen), the profile menu, search from the top bar and on a phone, the skip link, the `aria-current` marking, waiting counts. Recorded, not re-run |
| "auth guard and bare mode unchanged" | specs: no navigation on the login page, navigation shown once logged in, login and logout flows, another-tab and wake-up cases |
| "V-1 at ten widths" | **Deviation.** V-1 in the criteria lists ten widths; `layout.pw.ts` runs four (320, 390, 820, 1440, `layout-helpers.ts`). Overflow is checked on every route at those four. The criteria text was not changed |
| "smoke green" | recorded green at the phase gate (`ui-checks`, `af64f44`) |
| "`architecture-reviewer` and `design-reviewer` verdicts recorded" | **Missing.** No verdict of either kind is recorded for the shell in the docs or the commit bodies (searched) |
| K-1 (skip link first, tab order follows reading order), K-12 (dialog, tooltip focus and Esc) | skip-link and Escape-return specs exist; no browser test targets the rail, bottom bar, More sheet or skip link (the e2e suite covers routes, not the shell) |
| Visual baselines | shell and Overview baselines regenerated on CI and committed (`af64f44`) |

**Defects found and resolved:** the phone bottom bar was suspected of overlapping content during the Dashboard review; measured at 390x844 it was a capture artefact, shell unchanged (`dashboard-review.md` section 9).
**Outstanding reviewer verdicts:** both, for P3-04 as written. You can approve without them, or have them run first (one Opus `architecture-reviewer` read of the shell's focus and guard behaviour; a `design-reviewer` pass on the screenshots above).
**Remaining deviations and limitations:** the built search box says "Search payee or note…" (`app.html`), the mockup said "Search or jump to…"; the rail already shows at 820 (its source comment says from 760px, while `implementation-plan.md` and the commit say 760px too), so the mockup's 820 view and the build agree, but the 1180px figure that applies to the Transactions pane does not apply to the rail; ten-width V-1 is four in practice; no 360, 414, 768, 1024, 1280 or 1920 shell shots; no browser test of the shell itself; no screen-reader pass (P6).

## 3. G-TX-B: the built Transactions screen (P3-14 to P3-18)

**You approve:** the built list, filters, inspector (pane at 1180px and up, dialog 760 to 1180, sheet below) and related-payment behaviour. The mockup (G-TX-M) is approved, with your corrections recorded in `transactions-design.md`.

| Picture | Where | Note |
|---|---|---|
| Mockup (35 PNG) | `prototypes/transactions/` | list, filters, inspector, link, empty, loading, error states |
| Earlier built | `evidence/P3-tx-built/` (29 PNG), `evidence/P3-tx-related/` (before and after, 25 PNG) | made 2026-12-04, before `392a271` and, for the related shots, before the in-place-inspector fix `6590d3b` and `0c96e70`: stale for the related-payment behaviour |
| **Fresh** built | `evidence/P3-owner-review/transactions/` (21 PNG) | taken from `893bb2b` on 2026-12-05 with 154 invented rows: list at 1440, 820, 390, 320; scrolled at 390; inspector at the same four widths (pane, dialog, sheet, sheet); filters open and filtered-empty at 390 and 320; loading and error at 1440 and 390; related payment before and after following it at 1440 and 390 (the Past payments list, details replaced in place, Back shown). Observed: Enter on a row puts focus on the pane heading at 1440 and on Close in the dialog or sheet below; Escape returns focus to the same row at all four widths |

Not captured fresh: 820 versions of filters-open, filtered-empty, loading and error; the bulk-apply panel and the 1000 to 1280px pane widths (the earlier set has them, taken before the later fixes); empty-nodata and empty-period states (mockup only). Side by side, by name: list-320/390/820/1440 against the mockup `list-*`; `filters-open-*` against `filters-*-open`; `filtered-empty-*` against `state-empty-filtered-*`; the related shots against `inspector-1440-link`. The mockup has loading, error and empty states that the earlier built set lacked; the fresh set adds loading and error.

| Criterion | Evidence |
|---|---|
| T-1 amounts never clipped, T-2 payee, signed amount, category and account at 320 and 390, T-5 left-out and flagged rows in words, T-6 row as one `<button>`, `aria-current`, ring | `layout` and `a11y` specs (recorded: 171 browser checks pass); component specs |
| T-3, T-4 (advisory) | not separately recorded |
| T-7 the Dashboard dialog's list matches the page's list at the same width | container-width spec (recorded) |
| F-3, F-5 left-out rows labelled; a manual category never shown as rule output | specs (recorded) |
| K-3, K-12 inspector: focus in, trapped, Escape, return to opener; resize across 1180px keeps focus | keyboard and resize specs; `architecture-reviewer` on the focus model: pass with findings, fixed (`392a271`) |
| URL-state filters survive reload; review count equals the Review chip | specs (recorded) |
| Unit tests | 109 files, 2191 pass (recorded, not re-run) |
| P3-18: "Findings addressed; owner approves the rendered screens" | findings addressed (below); your approval is the open part |

**Defects found and resolved**
- A payment under Past payments opened a second complete inspector in a new dialog over the first. Fixed in `6590d3b`: one inspector with a trail of rows; following a payment replaces the details in place, Back (44px under touch) returns, Escape or Close ends the whole inspector.
- Closure review (`architecture-reviewer`), fixed in `0c96e70`: Back and following share one unsaved-save guard; a refused apply after the details left is reported by the snackbar; a carried Undo moves to the snackbar and is dropped once sent; clicking the open row does not rebuild it; the list of all payments closes with the details that opened it.
- Your G-TX-M corrections (chevron inset, salary under Spends fixture, action bar, sticky headers and focus rings, review count, states): built in `392a271`.

**CI result after the merge of `893bb2b` (180 passed, 3 failed), two kinds of failure:**
- *Genuine defect, fixed 2026-12-07 (local commit, not pushed):* `[T-2] /transactions @320`. At that width the payee box was 126px on CI, so "Demo Broadband Services" wrapped to three lines, the clamp cut the third, and 13 of the 14 required characters showed (rows 149 and 154). Fixed in `tx-list.scss` only: below 340px of list width the row's side padding is 8px (was 12px) and the column gap 8px (was 10px), and the day heading's side padding follows. Reproduced locally by narrowing the viewport to 317px (payee box 126px) with the real fixture. Evidence: `evidence/P3-tx-320-fix/` (30 before and after PNG, 316 to 1440px).
- *Expected, not a defect:* `visual` `transactions @390` and `@1440` differ from `transactions-390.png` and `transactions-1440.png`. Those baselines were committed on 2026-12-03 (`af64f44`), before the screen was rebuilt (`392a271`, `6590d3b`, `0c96e70`). They are regenerated on CI at P3-24 after you approve G-TX-B (`task-breakdown.md`); the assertion is not skipped or loosened, so CI stays red on those two tests until then.

**Verification of the 320px fix.** Windows (Chrome channel, scratch server, invented fixture): passed. Layout and accessibility projects 168 passed, the fixture check clean at 316, 317, 320, 360, 390, 414, 820 and 1440px, full unit suite 109 files and 2191 tests passed. **Linux CI (bundled Chromium): pending**, because that is where the failure appeared; the fix gives the payee about 10px more, against the roughly 3px difference seen. The three 320px screenshots with rows in this pack (`list-320`, `inspector-320`, `filters-open-320`) were retaken on 2026-12-07 from the fixed build; `filtered-empty-320` shows no rows and is unchanged; every other file is still from `893bb2b`.

**Deferred technical debt (not part of the gate, in `backlog.md`):** the `tx-list.scss` budget warning (6.72 kB against 5 kB, error at 8 kB) and the truncation of unbroken payee names (an ellipsis after 12 to 14 characters below 400px).

**Outstanding reviewer verdicts:** `architecture-reviewer` on the focus model is recorded (pass with findings, fixed). **No `design-reviewer` verdict** exists for Transactions; P3-18 makes it conditional on escalation, and none is recorded.
**What still blocks closing G-TX-B (2026-12-07):**
1. Your approval of the rendered screens (P3-18); nothing here substitutes for it.
2. Linux CI has not yet run the 320px fix (T-2 at 320 is expected to pass).
3. The two `visual` Transactions tests stay red until the P3-24 regeneration, which follows your approval (and needs the push approval, G-PUSH, to run on CI).
4. Optional, your call: a `design-reviewer` verdict, and U1 and U4 from G-TX-M.

**Remaining deviations and limitations (recorded in `transactions-design.md`):** Escape and Close end the whole inspector, Back is the step back; "All payments" stays a list popup; with the history popups open, crossing 1180px does not move them; a bulk Undo sent after the same row was changed by hand to another value and back would overwrite it (needs a row version, backend scope); `tx-list.scss` is 6.66 kB against a 5 kB budget warning (error at 8 kB). Not exercised: NVDA on the row buttons, real touch hardware, an open dropdown inside the pane beyond Escape. Visual baselines for Transactions are CI-only and stale (closed at P3-24, not now). Open from G-TX-M: U1 (balance-break detail) and U4 (differences 2, 6 and 7).

## 4. What is still missing, and the cheapest way to close each

| Gap | Affects | Cost |
|---|---|---|
| Owner answer | all three gates | yours |
| Shell `architecture-reviewer` and `design-reviewer` verdicts | G-SHELL-B | one Opus read and one Opus screenshot pass; optional, you decide |
| Browser test of the shell itself (rail, bottom bar, More sheet, skip link) | G-SHELL-B | small Playwright spec; not planned unless you want it |
| Ten-width V-1 (four are run) | G-SHELL-B and every screen | a decision on whether to change the criteria text or the spec; neither was touched here |
| Transactions `design-reviewer` verdict | G-TX-B | optional |
| Screenshots at 360, 414, 768, 1024, 1280, 1920 | both built gates | not captured; four widths follow the project's few-widths rule |
| Screen-reader pass, real device | both | P6 |

# Owner review pack: G-SHELL-M, G-SHELL-B, G-TX-B

Written 2026-12-05, **amended 2026-12-07**. Written for the owner. This pack prepares your review; it approves nothing. Approvals are recorded only where the owner gave them: on 2026-12-07 G-SHELL-M was approved and G-SHELL-B and G-TX-B were decided in principle (sections 1 to 3), none is inferred from the merged PRs, the tests or the review reports. The tracked summary of every gate is `implementation-plan.md` section 9. Facts below were gathered read-only (an inventory of docs, commits and screenshots) and, for the fresh built screenshots, from a scratch server with invented data. Nothing was added to the Overview, which stays accepted (G-DASH-B).

**What to do.** For each gate, look at the pictures listed, read the criteria table, then give the final approval. Section 4 is the single list of what is still open and what blocks each gate.

**Where the pictures are.** Every picture named here is on the owner's machine only: `prototypes/` and `evidence/` are git-ignored (D-UI-14), so a clone of the repository has this text but not the images. Paths are relative to `docs/ui-redesign/`.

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
**Limitations:** the full command menu is P5; session-warning and re-login restyle are P4; `.bare` mode (login, setup) is untouched. The mockup's top bar says "Search or jump to…"; U2 was settled in the build (the shell was left untouched), so the built shell's "Search payee or note…" is the intended text.
**Owner decision 2026-12-07:** Option A, approved (decided together with G-SHELL-B). **G-SHELL-M: approved.**

## 2. G-SHELL-B: the built shell (P3-04, built in `041c4ec`)

**Owner decision 2026-12-24: G-SHELL-B: approved**, after the visual review of the shell pictures (section 5). The record below was written before it.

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
| "V-1 at ten widths" | **Resolved 2026-12-07 (owner decision 2b).** `layout.pw.ts` ran four widths (320, 390, 820, 1440) while the criteria listed ten; V-1 is now defined as those four, with other widths only as targeted checks for a breakpoint-specific defect (`acceptance-criteria.md`, `implementation-plan.md`, `design-system.md`, `decisions.md`). Overflow is checked on every route at the four |
| "smoke green" | recorded green at the phase gate (`ui-checks`, `af64f44`) |
| "`architecture-reviewer` and `design-reviewer` verdicts recorded" | **Missing.** No verdict of either kind is recorded for the shell in the docs or the commit bodies (searched) |
| K-1 (skip link first, tab order follows reading order), K-12 (dialog, tooltip focus and Esc) | skip-link and Escape-return specs exist; no browser test targets the rail, bottom bar, More sheet or skip link (the e2e suite covers routes, not the shell) |
| Visual baselines | shell and Overview baselines regenerated on CI and committed (`af64f44`) |

**Defects found and resolved:** the phone bottom bar was suspected of overlapping content during the Dashboard review; measured at 390x844 it was a capture artefact, shell unchanged (`dashboard-review.md` section 9).
**Reviewer verdicts (decided 2026-12-07, owner Option B):** one focused `architecture-reviewer` pass on focus management and authentication guards; the separate `design-reviewer` requirement is waived; final approval remains subject to your visual review. **Verdict: FAIL on focus management; the auth guards are sound.**
- *Must fix before approving G-SHELL-B* (task P3-04a, authorised and built 2026-12-07): (1) the skip link reloads the app and lands on `/dashboard#main` from any other route, because the page has `<base href="/">` and the link is a plain `href="#main"`. Reproduced in a browser at 1440 and 390 from `/transactions` and `/rules`; the one existing test reads the attribute and never presses the link. (2) No route change moves focus to `main`, which P3-04 required. (3) The session warning takes focus from an open dialog or the Transactions inspector and returns it blindly.
- *Verified sound:* guard decisions and no redirect loops, the `next` return path, nothing protected rendering before the guard, bare mode, 401 handling and the re-login box, another-tab sign-out, logout, the More sheet's trap, Escape and focus return.
- *Notes only* (`backlog.md`): no `aria-expanded` on More; the tooltip vanishes when the pointer moves onto it; the profile menu has `role="menu"` without arrow keys; resizing across 760px drops focus; the bottom bar precedes `main` in tab order on phones; some expiry paths go to the login page and lose unsaved input; Back closes the re-login box.
- *Not verified:* focus rings on the rail, bottom bar, profile and search buttons (global styles not read); the warning's stacking against dialogs; screen-reader announcements.
- *Your choices (decided 2026-12-07):* P3-04a authorised; expiry found by "Stay logged in" or on wake uses the re-login box; the phone tab order is corrected.
- *After P3-04a (implemented and validated, one closure review with one narrow defect fixed):* all three must-fix items and the expiry and tab-order choices are built, with real-key browser tests. G-SHELL-B now waits only on your visual review; the pictures below are unchanged by it.
**Remaining deviations and limitations:** the built search box says "Search payee or note…" (`app.html`), the mockup said "Search or jump to…"; the rail already shows at 820 (its source comment says from 760px, while `implementation-plan.md` and the commit say 760px too), so the mockup's 820 view and the build agree, but the 1180px figure that applies to the Transactions pane does not apply to the rail; V-1 is now the four standard widths; no 360, 414, 768, 1024, 1280 or 1920 shell shots; no browser test of the shell itself; no screen-reader pass (P6).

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
- *Genuine defect, fixed 2026-12-07 in commit `4b0ab38` (accepted by the owner; it is on `origin/main` as of 2026-12-07):* `[T-2] /transactions @320`. At that width the payee box was 126px on CI, so "Demo Broadband Services" wrapped to three lines, the clamp cut the third, and 13 of the 14 required characters showed (rows 149 and 154). Fixed in `tx-list.scss` only: below 340px of list width the row's side padding is 8px (was 12px) and the column gap 8px (was 10px), and the day heading's side padding follows. Reproduced locally by narrowing the viewport to 317px (payee box 126px) with the real fixture. Evidence: `evidence/P3-tx-320-fix/` (30 before and after PNG, 316 to 1440px).
- *Expected, not a defect:* `visual` `transactions @390` and `@1440` differ from `transactions-390.png` and `transactions-1440.png`. Those baselines were committed on 2026-12-03 (`af64f44`), before the screen was rebuilt (`392a271`, `6590d3b`, `0c96e70`). They are regenerated on CI in P3-24a (split from P3-24 on 2026-12-07) after you approve G-TX-B; the assertion is not skipped or loosened, so CI stays red on those two tests until then, and green CI is required before further UI implementation starts (`implementation-plan.md` section 9).

**Verification of the 320px fix.** Windows (Chrome channel, scratch server, invented fixture): passed. Layout and accessibility projects 168 passed, the fixture check clean at 316, 317, 320, 360, 390, 414, 820 and 1440px, full unit suite 109 files and 2191 tests passed. **Linux CI (bundled Chromium): passed, read 2026-12-15** (run 47783172703 on `4b0ab38`: `[T-2] /transactions @320` and `@390` passed; `ui-checks` 181 passed, 2 failed, both the stale Transactions visual baselines); it matters because that is where the failure appeared; the fix gives the payee about 10px more, against the roughly 3px difference seen. The three 320px screenshots with rows in this pack (`list-320`, `inspector-320`, `filters-open-320`) were retaken on 2026-12-07 from the fixed build; `filtered-empty-320` shows no rows and is unchanged; every other file is still from `893bb2b`.

**Deferred technical debt (not part of the gate, in `backlog.md`):** the `tx-list.scss` budget warning (6.72 kB against 5 kB, error at 8 kB) and the truncation of unbroken payee names (an ellipsis after 12 to 14 characters below 400px).

**Reviewer verdicts:** `architecture-reviewer` on the focus model is recorded (pass with findings, fixed). No `design-reviewer` verdict exists for Transactions; P3-18 makes it conditional on escalation, and none is recorded.
**Owner decision 2026-12-07 (Option A):** G-TX-B is approved subject to (a) your approval of the rendered screens and (b) Linux CI verification of the 320px fix (condition C1). **Not yet approved.** G-TX-M's open items are closed: U1 keep as built (a balance difference from the API and a mark-as-checked action are future product improvements); U4 differences 2 and 6 accepted subject to your final visual approval, difference 7 deferred to P5. What still blocks the gate is listed once, in section 4.

**Remaining deviations and limitations (recorded in `transactions-design.md`):** Escape and Close end the whole inspector, Back is the step back; "All payments" stays a list popup; with the history popups open, crossing 1180px does not move them; a bulk Undo sent after the same row was changed by hand to another value and back would overwrite it (needs a row version, backend scope); `tx-list.scss` is 6.72 kB against a 5 kB budget warning (error at 8 kB). Not exercised: NVDA on the row buttons, real touch hardware, an open dropdown inside the pane beyond Escape. Visual baselines for Transactions are CI-only and stale (regenerated in P3-24a after G-TX-B). U1 and U4 from G-TX-M are closed (above).

## 4. Open items and blockers (the single list, 2026-12-07)

| # | Item | Gate | Blocks the gate? | Who and what |
|---|---|---|---|---|
| 1 | Final approval from your visual review of the pictures in sections 1 to 3 | G-SHELL-B, G-TX-B | **yes**, for G-TX-B only (G-SHELL-B approved 2026-12-24) | you |
| 2 | Shell focus fixes, P3-04a (section 2) | G-SHELL-B | no longer: **implemented and validated**, local commit | none |
| 3 | Linux CI result for the 320px fix (T-2 at 320); `4b0ab38` is already on `origin/main` | G-TX-B (condition C1) | no: **met** | read 2026-12-15 with `gh`: T-2 at 320 passed on Linux (run 47783172703) |
| 4 | The two Transactions visual baselines regenerated (P3-24a) | none | no: expected failure, not a defect | after G-TX-B and the push; delivers green CI. **Done 2026-12-15** (`da499f5`, three images, CI green) |
| 5 | Owner choices from the shell review: expiry paths and the phone tab order | G-SHELL-B | no | decided 2026-12-07 and built; one open note: the warning is unreachable by keyboard under a modal dialog (`backlog.md`) |
| 6 | Browser test of the shell itself (rail, bottom bar, More sheet) | G-SHELL-B | no | P3-04a added three keyboard tests; the rest is optional |
| 7 | Transactions `design-reviewer` verdict | G-TX-B | no | optional |
| 8 | Screenshots at 360, 414, 768, 1024, 1280, 1920 | both built gates | no | targeted checks only (V-1 is four widths) |
| 9 | Screen-reader pass, real device | both | no | P6 |
| 10 | Deferred technical debt: the `tx-list.scss` budget and unbroken payee names | none | no | `backlog.md` |

## 5. Pictures for the final visual approval (shortlist, 2026-12-07)

All local (see "Where the pictures are"). Paths are relative to `docs/ui-redesign/`.

**G-SHELL-B** (`evidence/P3-owner-review/shell/`, taken from `893bb2b`): `shell-1440`, `shell-820`, `shell-390`, `shell-320`, `shell-390-more-open`, `shell-1440-skiplink-focus`, `shell-390-focus-ring`. The skip-link picture shows the focus ring only; it does not show the reload defect in section 2.

**G-TX-B** (`evidence/P3-owner-review/transactions/`): `list-1440`, `list-390`, `list-320` and `inspector-320` (both retaken 2026-12-07 after the 320px fix), `inspector-1440`, `inspector-390`, `filters-open-390`, `filtered-empty-390`, `loading-390`, `error-390`, `related-1440` and `related-390` (with their `-before`). The fix itself: `evidence/P3-tx-320-fix/before-fixture-317.png` against `after-fixture-317.png`, and `after-fixture-320.png`. `inspector-1440` and `list-390` also show the selection ring and the copy of G-TX-M differences 2 and 6.

**G-RULES-M** (`prototypes/rules/`, rebuilt 2026-12-07 with "Preview a run"): `main-1440`, `main-820`, `main-390`, `main-320`, `draft-1440`, `draft-390`, `edit-1440`, `edit-errors-390`, `preview-1440`, `preview-390`, `confirm-390`, `history-1440`. `proposal-counts-1440` shows the deferred Track F ideas and is not part of the approval.

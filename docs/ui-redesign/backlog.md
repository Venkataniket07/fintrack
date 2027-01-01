# UI redesign backlog

Findings that are not part of an approved phase. Nothing here is scheduled.

## Account lifecycle metadata and applicability-aware statement coverage

**Problem.** Statement coverage (`coverage.uncovered`, the summary's `coverage`, the monthly `coverage`) treats every day before an account's first statement as a missing day. An account opened in August, or one that was closed, makes earlier or later months `partial` for the whole page, and the warning near the headline figure then says statements are missing that never existed.

**Not to do.** Infer an opening date from the first imported statement (a user may simply not have imported the older ones, and that is a real gap), or add a migration as a side effect of a page redesign.

**Proposed.** An explicit, user-entered opened and closed date on an account (schema migration, accounts page field, API), and coverage that counts only the days an account was open. Decide then how a closed account with later statements, and an account with no dates, are shown. Affects the callers of `backend/app/coverage.py` (`services/reports.py`, `services/recurring.py`, `services/history.py`), the accounts API and page, and the Dashboard's warning and statements card.

**Until then.** Documented as a known limitation in [dashboard-review.md](dashboard-review.md) section 9.

## Transactions list: style budget and unbroken payee names

**Problem.** (1) `tx-list.scss` is 6.72 kB against the 5 kB component-style warning budget (the error limit is 8 kB); the budget warning shows on every build. (2) A payee with no spaces (46 characters in a probe) cannot wrap, so below 400px of list width it ends in an ellipsis after 12 to 14 characters, short of the T-2 figure of 14. Names with spaces are fine. The T-2 check runs on the seeded fixture, which has no such name.

**Not to do.** Relax T-2, or change the fixture to hide it.

**Proposed.** Split the empty, skeleton and pane styles out of `tx-list.scss` (or raise the budget by decision). For the payee, test `overflow-wrap: anywhere` on `.rt` under 400px so a long unbroken name takes its two lines.

**Until then.** Deferred technical debt, recorded 2026-12-07 with the 320px fix; see [transactions-design.md](transactions-design.md) and [p3-owner-review.md](p3-owner-review.md).

**PRs raised (2027-01-01, pending merge):**
- `refactor/tx-list-scss-split` (`2d14c16`): splits state and pane styles out of `tx-list.scss`.
- `fix/tx-list-payee-wrapping` (`04ee205`): wraps unbroken payee names below 400px in `tx-list`.

## Transactions: balance difference and mark-as-checked (U1)

**Problem.** A row flagged for a balance break cannot say by how much, because a row does not carry the previous balance; and there is no "mark as checked", so the flag keeps the row in Review until something changes it.

**Proposed (owner, 2026-12-07: future product improvements).** The API returns the balance difference with the row (backend scope, needs approval), and a mark-as-checked action (a persistence decision, see D-UI-17). Not a client-side computation: it is wrong at page edges and for same-day order.

**Until then.** The flag's message names the printed balance after the row and asks the person to check this row and the one before it; see [transactions-design.md](transactions-design.md).

## Shell: focus and session notes (focused review of 2026-12-07)

The must-fix items were done as P3-04a (2026-12-07; [implementation-plan.md](implementation-plan.md) section 9), and so were the phone tab order and the expiry paths below. The rest are notes, none scheduled:
- The More button has no `aria-expanded` (`design-system.md` asks for it). **PR raised:** `fix/more-button-aria-expanded` (`7cb4b6f`, pending merge).
- The rail tooltip has `pointer-events: none`, so it vanishes when the pointer moves onto it (WCAG 1.4.13); it is `aria-hidden` rather than `role="tooltip"`, acceptable because it repeats the accessible name.
- The profile menu uses `role="menu"` but moves no focus and has no arrow keys; a disclosure or the full menu pattern would be consistent.
- Resizing across 760px drops focus when the focused rail link or More button is hidden.
- While a modal dialog is open the session warning cannot be reached by keyboard (its layer is below the dialog's and the dialog traps Tab). The CDK hides the page from a screen reader then, so the warning is announced through the CDK announcer with "Close this dialog first", and it takes focus once the dialog closes. Raising the warning above dialogs is rejected (it would break containment).
- While the session is held under the re-login box, a login in another tab is ignored until the password is typed here (as with a refused request).

## Rules: `billpay` in the card-bill category (closed 2026-12-15, owner decision)

The bare keyword `billpay` is back in `credit_card_payment` (`backend/categories.yaml`, `test_billpay_shipped_rules.py`). The real data had 8 billpay rows, all card bills, and no utility bill, so the narrower phrases of 2026-12-08 matched none of them. Only one risk is left, and it is not scheduled: the category is listed before `bills_utilities`, so a utility bill whose narration has the word `billpay` would land in the card-bill category. Revisit if the data ever shows one (the options were the DSL rule on `billpay dr <bank>`, or moving `bills_utilities` up, which changes precedence for every card keyword). The yaml is read only when no ruleset is active, so existing installations are unchanged by this edit.

## Frontend structure notes (conformance review of 2026-12-24)

Low severity; no behaviour is wrong and none is scheduled.
- `pages/jobs/jobs.scss` uses the Rules stylesheet (`../rules/_rules-common`) and repeats its `.box.bad` rule. **PR raised:** `fix/jobs-scss-cleanup` (`515bc48`, pending merge) removes the duplicate `.box.bad` rule; the `_rules-common` import remains.
- Pure helpers in page folders were moved to `shared/` (`shared/import-summary.ts` and `shared/ruleset-edit.ts`), removing the cross-folder imports from `shared/open-import.ts` and `rules.service.ts`. (Resolved)
- Some components do paise arithmetic (`dash-hero.ts`, `dash-needs.ts`, `dash-trend.ts`, `tx-history.ts`). "Left over" (`leftOf` in `dash-kpis.ts`) was consolidated into `dash-math.ts` alongside `splitOf`.
- `session-warning.scss` writes its own shadow colour (alpha 0.6) where `--ft-shadow-overlay` (alpha 0.5) exists. **PR raised:** `fix/session-warning-shadow-token` (`574af50`, pending merge).

The off-scale paddings and gaps the same review saw are advisory only and are left as they are.

## Phase 3 review notes (2026-12-24)

- Rule sentences leave out `.00` on amounts (`condition.ts`), while D-UI-5 asks for two decimals outside summaries. Nothing is rounded. **PR raised:** `fix/rule-amount-decimals` (`f042a6c`, `f1e8da3`, pending merge).
- Pressing the browser's Back button closes the rule or category dialog without the question that Escape, Close, Cancel and a click outside now ask. **PR raised:** `fix/rules-dialog-back-confirm` (`be62b44`, `d2067e4`, pending merge).

## Accounts (P4-01, 2026-12-24)

- Undo on the own-name answer (screen-redesign 4): the API has confirm and reject only.
- "Balance does not match" should name the first break: `statements` on the accounts API gives pass or fail only.

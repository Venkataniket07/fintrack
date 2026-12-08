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

## Transactions: balance difference and mark-as-checked (U1)

**Problem.** A row flagged for a balance break cannot say by how much, because a row does not carry the previous balance; and there is no "mark as checked", so the flag keeps the row in Review until something changes it.

**Proposed (owner, 2026-12-07: future product improvements).** The API returns the balance difference with the row (backend scope, needs approval), and a mark-as-checked action (a persistence decision, see D-UI-17). Not a client-side computation: it is wrong at page edges and for same-day order.

**Until then.** The flag's message names the printed balance after the row and asks the person to check this row and the one before it; see [transactions-design.md](transactions-design.md).

## Shell: focus and session notes (focused review of 2026-12-07)

The must-fix items were done as P3-04a (2026-12-07; [implementation-plan.md](implementation-plan.md) section 9), and so were the phone tab order and the expiry paths below. The rest are notes, none scheduled:
- The More button has no `aria-expanded` (`design-system.md` asks for it).
- The rail tooltip has `pointer-events: none`, so it vanishes when the pointer moves onto it (WCAG 1.4.13); it is `aria-hidden` rather than `role="tooltip"`, acceptable because it repeats the accessible name.
- The profile menu uses `role="menu"` but moves no focus and has no arrow keys; a disclosure or the full menu pattern would be consistent.
- Resizing across 760px drops focus when the focused rail link or More button is hidden.
- While a modal dialog is open the session warning cannot be reached by keyboard (its layer is below the dialog's and the dialog traps Tab). The CDK hides the page from a screen reader then, so the warning is announced through the CDK announcer with "Close this dialog first", and it takes focus once the dialog closes. Raising the warning above dialogs is rejected (it would break containment).
- While the session is held under the re-login box, a login in another tab is ignored until the password is typed here (as with a refused request).

## Rules: `billpay` lands in the card-bill category (P3-19b, 2026-12-07; shipped file corrected 2026-12-08)

**Corrected 2026-12-08 (owner chose option 2).** In `backend/categories.yaml` the keyword `billpay` is replaced by `card billpay`, `billpay card` and `billpay cc`; nothing is reordered. `card billpay` is backed by an invented case already in the tests; `billpay card` and `billpay cc` are mirror forms chosen without real narrations, so the owner should confirm them against the bank's real card-bill rows (a card row that uses another form stays uncategorised and hand-taggable; it is not miscategorised). A row with both a card phrase and a utility word goes to `credit_card_payment` when the phrase is adjacent ("BILLPAY CARD TEST ELECTRICITY"), because that category is listed first. **Existing installations are unchanged by the edit:** `categories.yaml` is read only when no ruleset is active (a new, restored or erased database); an active ruleset keeps its own rules and no transaction is recategorised. To apply it, import the edited file (`python -m app.tools.rules_import`, which stores it as a draft), publish the draft, and run the rules, each under the owner's separate approval. The text below is the original finding.

The shipped `credit_card_payment` keyword `billpay` is the bank's generic bill-payment service word, so BILLPAY rows for electricity, broadband and water land in "Credit card bill". `credit_card_payment` is listed before `bills_utilities` and a keyword may sit in one category only, so the specific utility word never wins; a credit with the same narration lands there too. This is rule content, not an engine fault: the engine matches whole words, case-insensitively, and the first listed rule wins. Options for the owner: (1) drop `billpay` and tag by hand; (2) replace it with card-specific phrases from the bank's card narration; (3) move `bills_utilities` above `credit_card_payment`, which changes precedence for every card keyword and should be checked with a rules preview on a copy first. Existing rows keep their category until the next rules run. Nothing was changed; `categories.yaml` and stored rules are untouched.

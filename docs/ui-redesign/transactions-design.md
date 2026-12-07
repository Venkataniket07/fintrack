# Transactions mockup (P3-13, gate G-TX-M)

Design only: a local prototype, no application code. Source of truth for the screen is [screen-redesign.md](screen-redesign.md) section 2; the look comes from the built shell and tokens ([design-system.md](design-system.md)). All data is invented. Nothing here decides a D-xx.

Prototype: `prototypes/transactions/` (local, git-ignored). Rebuild with Node 24: `node build.mjs [name]` after `npm run build` in `frontend/`. Every PNG sits beside its `.html`. Status: **approved (G-TX-M) and built** (see "As built" and "Related payments"); this file keeps the mockup record, so its "Open decisions" and "Checks done on the prototype" are the state at that gate.

## What is rendered (35 views, 320 / 390 / 820 / 1440)

| View | Files |
|---|---|
| Main view, inspector open: pane (1440), dialog (820), bottom sheet (390, 320) | `main-1440`, `main-820`, `main-390`, `main-320` (crore-size row); `main-1440-scrolled` shows the sticky day headers and a focused row under them |
| List alone | `list-1440-closed`, `list-820`, `list-390`, `list-320` (the last two with Spends and one account on) |
| Phone filter panel open | `filters-390-open`, `filters-320-open` |
| Inspector at 1440: category picker, after a pick (saved line, similar rows, sticky Apply bar), link-to-my-account | `inspector-1440-picker`, `-saved`, `-link`; `focus-1440` (row focused and selected) |
| States, each at all four widths | `state-loading-*`, `state-empty-nodata-*`, `state-empty-period-*` (new), `state-empty-filtered-*`, `state-error-*` |

Data covers a 96-character payee, a ₹1,23,45,678.90 credit, a manual category next to a rule category, a flagged row, confirmed and suggested transfers, a left-out row, an untagged row and a person-tinted row. List views now filter the fixture with the API's own kind rules (`repo/transactions.py` `_kind_term`), and the build stops if Spends ever holds a credit, a left-out row or another account's row.

## Decisions (kept from the first pass unless a correction below says otherwise)

- **Row.** One `<button>` per row in a `<ul>`, grouped by day under a sticky `h2`. Table from 700px of list width (container query); two lines below, with the amount on line 1. Below 400px the payee may take two lines; below 340px the avatar goes. Selection is a 2px inset ring in the action colour plus a surface step (`aria-current`); the focus ring stays the white 2px outline.
- **Status in words, not side bars** (approved): `Review: balance break`, `Left out of totals`, `Transfer suggested`. The category column already says "Transfer", so the confirmed-transfer pill now reads only "Left out of totals".
- **Money** (approved): debits neutral, credits green with `+`, `Dr`/`Cr` after the amount.
- **Inspector** is one content block in three presentations: pane (380px, sticky), dialog (560px), bottom sheet (86vh). With the pane open the list resizes (approved).
- **Not shown on purpose:** no filtered totals (D-UI-6, D-UI-15), no "R" shortcut (D-UI-17), no bulk selection.

## Corrections made (G-TX-M list)

1. **Chevron inset.** Cause: the mockup drew native `<select>`s, whose chevron sits about 7px from the border. The app turns every `select` into the shared dropdown (`shared/dropdown.ts`, `styles/_dropdown.scss`); the mockup now draws that markup, with its real CSS. Measured on all of them: chevron stroke 15.5px from the outer edge, inside the 14 to 16px target. **No shared CSS change is needed, so no approved screen (shell, Dashboard) changes.** If the owner wants it larger anyway, the one value is `padding` in `.sel-btn` (`0 10px 0 12px`); every shared dropdown would move with it.
2. **Salary under Spends.** A fixture defect, not a filtering defect: list views always drew every row whatever the chips said. The fixture now filters with the API rule (Spends = counted debits, not investments, not left out). Rohan Mehta stays in Spends: a suggested transfer counts until confirmed, as in the API.
3. **Skeletons in empty data.** The ghost rows are gone. Loading, empty (three kinds), error and populated are separate markup; loading carries `aria-busy` and a hidden status line. Whether the component keeps them exclusive is an implementation test (deferred).
4. **Clipping at sticky day headers.** Cause: the opaque header overlays rows scrolling beneath it, which cut a row off mid-line with no edge, and a keyboard-focused row could land under it (WCAG 2.4.11). Fix: a 10px fade under the header, and `scroll-margin: 104px 0 84px` on rows (top bar 56 + header; bottom is the phone tab bar). Checked: with the page at 420px, focusing the Swiggy row puts its top at 104px, below the header's 90px bottom. A second defect found while checking: with the page at the top, the pane started 245px down and its bottom fell below the fold at 1440×900. Fix: when the pane is open the filters move into the list column, so the pane starts level with the filters and stops 156px short of the window height; its bottom is at 884px of 900.
5. **Desktop skeleton columns.** Skeleton rows are the real row grid with bars in the cells; column widths match the loaded list at 1440 and 820, and phone skeletons are the two-line row at the real height.
6. **Search labels.** The top bar says "Search or jump to…" (its `aria-label` already said so, so the visible text now matches it). The page box says "Search this period by payee or note…" (phones: "Search this period…") with the label "Search transactions in this period". The period is the one in the header.
7. **Balance-break message.** Uses only what the row carries: the printed balance after the row, the amount and its direction, the account. It says the printed balance is not the balance before the row less (or plus) the amount, then what to check: this row and the one before it in that account, against the statement; the app cannot tell which is off. It does not state the difference or the expected balance (see U1).
8. **Three empty states.** No imported transactions (import prompt, filters hidden, top-bar Import hidden); no rows in the period (names the month, Previous month and Import); no match for the filters (lists every applied filter, Clear filters).

Refinements: columns are `36 | payee (grows) | category (120 to 220) | account (96 to 160) | amount (144 min)`, row height 58px (was about 65), list gap 12px; the count sits above the list ("Showing 18 of 213 transactions", or "9 transactions" when all are loaded) and Show 100 more stays below; truncated payees carry a `title`, the row's accessible name is the whole row, and the inspector shows the full name; the last button bar of each inspector panel (Apply, Link) is sticky inside the scroll area; errors drop the trailing "Try again" because Retry sits beside them (the shared `app-load-failure` already has `retry=false` for it).

**Phones.** Collapsed, one row of chips under the search: `Review 24` (pressed when Review is on) and one removable chip per active filter, so the queue count stays in view. The search keeps its width; `Filters` carries a count badge, and at 320 it shrinks to icon plus count and stays beside the search. At 320 with two filters on, the chips wrap to a second row. Opening the panel hides this row and shows the full chip group, so no control appears twice.

## The nine differences from section 2

| # | Difference | Disposition |
|---|---|---|
| 1 | Review on phones | **Approved as the compact chip** beside active filters (rendered) |
| 2 | Selection ring in the action gold | Not ruled on. Kept under "retain the design direction"; confirm at final approval |
| 3 | Pills replace the flagged-row side bar | **Approved** |
| 4 | Neutral debits, green credits | **Approved** |
| 5 | Amount on line 1, two-line payee below 400px | **Approved** |
| 6 | Short copy changes | Not ruled on one by one. Kept, except the search placeholders, replaced by correction 6 |
| 7 | Category dots in the picker; native select or `@angular/aria` | Not ruled on. Stays with the D-UI-4 spike; the closed control is the shared dropdown |
| 8 | Pane not reserved, list resizes | **Approved**; refined by correction 4 (filters join the list column while the pane is open) |
| 9 | Paging line kept | Kept; the count moved above the list, the button stayed below |

## Open decisions for the owner (at G-TX-M; U2 and U3 were settled in the build; U1 and U4 closed 2026-12-07, see the end of this section)

- **U1. Balance break detail.** The row has no previous balance, so the difference is not available. Options: leave as drawn; compute it in the client when the previous row of the same account is loaded (wrong at page edges and for same-day order, which the importer settles from balances); or have the API return it with the row (backend scope, needs your approval). There is also no "mark as checked": the flag keeps the row in Review until something changes it. Both are product questions.
- **U2. Top-bar text.** "Search payee or note…" becomes "Search or jump to…". This touches the approved shell (`app.html` line 23, `app.spec.ts` line 224). Alternative: leave the shell and change only the page box.
- **U3. Pane layout.** Filters inside the list column while the pane is open (drawn). Alternative: filters stay full width and the pane stops about 260px short of the window height, which wastes room once the page scrolls.
- **U4.** Differences 2, 6 and 7 above.

**Closed 2026-12-07 (owner).** U1: keep as built; an API-provided balance difference and a mark-as-checked action are recorded as future product improvements in `backlog.md`. U4: differences 2 (selection ring in the action gold) and 6 (short copy changes) are accepted as built, subject to the owner's final visual approval at G-TX-B; difference 7 (category dots in the picker, native select or `@angular/aria`) is deferred to P5 with the P3-02 spike. U2 stays as settled in the build: the shell was not changed, its search box reads "Search payee or note…". **G-TX-B** is Option A: approval subject to the owner's approval of the rendered screens and to Linux CI verification of the 320px fix; not yet approved.

## Checks done on the prototype

Rendered at the four widths; each view measured in Chrome.
- No horizontal overflow, no clipped amount, no row wider than its box, smallest text 12px, in all 35 views. In every table view all rows share one category x-position, including the crore-size row.
- Every payee of 14 or more characters shows at least 15 at 320 and 390, including the 96-character one beside the crore-size amount (list and sheet).
- Touch: at 820 and below the pages ran with touch emulation (`pointer: coarse` true). Every control is 44px except the shell's 32px brand mark (unchanged; passes WCAG 2.5.8).
- Contrast, from the tokens as rendered: text 16.5, secondary text 9.8, tertiary 6.3 (5.8 on the raised surface), credit green 9.9, warn pill 6.0, action on its tint 8.8, button text on gold 10.2; non-text: selection ring 10.4, control edge 4.4, focus ring 16.5. All above 4.5 for text, 3 for the rest. Category dot hues were not measured.
- Focus: a 2px solid outline on a row, a chip, the dropdown, the search box and the close button; a selected and focused row shows both rings. Tab order is document order (filters, list, then the inspector); no tabindex.
- Sticky: the Apply and Link bars stay inside the pane's scroll area; at 1440×900 the pane bottom is in view at scroll 0 and when scrolled.

**Deferred to implementation** (a static prototype cannot show them): focus trap, Esc and focus return in the dialog and sheet; focus staying on the same row across 760 and 1180 while open; the open dropdown's keyboard model; screen-reader pass (design-system 5.9: 18 to 100 tab stops per page); the live count announcement; loading, empty, error and rows being exclusive in the component; real touch hardware.

## Risks for the build

- **Row semantics.** A `<button>` with `display: grid` and text spans only; the accessible name is the whole row. The NVDA question in design-system 5.9 stays open.
- **e2e and spec selectors.** `layout-helpers.ts` reads `button.row[data-open]`, `.rt`, `.category`, `.acct` and `.amt .ft-amount`; `dashboard.spec.ts` clicks `.list .row`. The mock renames `.category` to `.cat` and wraps category and account in `.sub`: keep the old hooks or change helper and spec in the same commit. `app.spec.ts` asserts the top-bar placeholder (U2).
- **Dashboard rows dialog re-uses `tx-list` (`locked`).** The list must stay a container-query component that emits "open" so the host picks the presentation. Two parameters: the day-header offset (56px on the page, 0 inside a dialog's scroll area, which also changes the row `scroll-margin`) and selection (no `aria-current` ring when the host opens a stacked dialog).
- **Focus model (P3-16).** Pane: no trap, Esc returns to the row. Dialog and sheet: trap, Esc, return to the row. One component, one open state.
- **Sticky layers.** Day header (z 2), top bar (4), tab bar (5), scrim (20), dialog and sheet (21): fix the order explicitly.
- **Column alignment.** Each row is its own grid. The 144px amount minimum keeps rows aligned up to about ₹1 crore; larger amounts shift that row by a few px. `subgrid` per day is the fix if it shows.
- **Two search boxes.** The top-bar button should focus the page search on this screen until Ctrl K lands in P5.
- **Pane width window.** Between 1180 and about 1250px the list beside the pane is under 700px, so it is already in the two-line layout. Check at 1180 and 1280.
- **Upkeep of the new phone chip row.** It repeats the Review chip and the active filters; one source (the filter signal) must feed both it and the panel.

## As built (P3-14 to P3-17)

The mockup is approved (G-TX-M); the build follows it. Differences and decisions, all inside the approved direction:

- **Where things live.** `tx-list` hosts the filters (projected) and the inspector, so the pane shares the list's `TransactionsService`. The existing `TxDetail` is reused unchanged for dialogs and sheets; in the pane it gets `DIALOG_DATA` and a `DialogRef` from an injector (`IN_PANE` switches its two-column form to a container query, because the pane is narrower than the window). No new dependency.
- **Focus model (P3-16).** The pane opens from 1180px (`media-matches.ts`). Pane: no trap, focus moves to its heading, Esc (not the Esc that closes one of its dropdowns), Close or a filter change closes it, focus returns to the row. Below 1180 the same row opens in the dialog or sheet. Crossing 1180 with a row open keeps that row open (pane becomes dialog and back). The Dashboard's rows dialog keeps `inspector="dialog"`, so its behaviour is unchanged.
- **Corrections from the owner's list.**
  1. *Action bar:* the link and similar-rows bars are sticky at the end of the form with no inner scroller, so they cover nothing once the form is scrolled to the end, and a focused row scrolls clear of them (`scroll-margin-bottom`).
  2. *Sticky headers and focus rings:* each day is its own group, so a heading is stuck only while its day is on screen and never stacks; headings have a fade, rows have `scroll-margin`, and the list has no `overflow` that clips the 2px outline.
  3. *Review count:* null (hidden, never 0) while it is being counted and after a failed count.
  4. *States:* loading, load error, no data, empty period, filtered empty and locked are separate `@switch` and `@if` branches; a spec asserts one at a time.
- **Refinements.** Columns: category capped at 184px, account at 144px, so the payee keeps the room (with the pane open the list is about 820px). Tablet: category and account fold under the payee below 700px, the payee takes two lines below 400px, and the amount never truncates. Balance break: a callout with the printed balance after the row and what the row did to it, and a line to check this row and the one before it; no difference to the previous row is shown (U1: not available without backend work, still open). The mobile filtered-empty state hides the removable filter chips because the empty state lists them itself.
- **U2 (top-bar text):** the shell is untouched; the page search says "Search all dates…" or "Search this period…" and has the label "Search all transactions" or "Search transactions in this period".
- **U3:** filters join the list column while the pane is open, as drawn.
- **Smaller deviations from the mockup:** the debit amount is neutral and credits are green (a debit is not an alert); the Review pill reads "Review: balance break" and so on, from `FLAG_PILL`; the Filters button on a phone drops its word below 360px and keeps the icon and the count.

## Related payments (fix after G-TX-B review)

A payment under Past payments opened a second, complete `TxDetail` in a new dialog over the inspector. Cause: not a width bug but the design. `openRowDetail` stacked a second inspector on the first through the first one's injector, which brought two inspectors, two scrollers, and a pane-sized layout flag (`IN_PANE`) that a popup inherited and shrank to the pane's width (fixed earlier by resetting the flag, which only treated the symptom). The same two components also drew the debit in the alert red, against the approved neutral debit.

Now: one inspector. `TxList` keeps `selected` (what is shown), `trail` (rows left) and `openedFrom` (the list row, which keeps its mark and gets the keyboard on close). A past payment calls `TxDetailData.open`; Back calls `TxDetailData.back`. In the pane the injector changes with the row; in a popup `TxDetailHost` does the same inside the one popup, so no dialog is stacked. `open-row.ts` and the `IN_PANE` reset are gone. The debit is neutral and the credit green in the head and in past rows.

- Deviation: Escape and Close end the whole inspector rather than step back; Back is the step back. "All payments" stays a list popup (it closes on a pick).
- Undo of a bulk apply made just before following: the detail that held it is gone, so it moves to the snackbar (six seconds, one message at a time) with the same rows and previous states; the server restores only rows still holding the applied value by hand, so a later edit is never overwritten. An apply answered after the details left is offered the same way.
- A note typed while an earlier save is in flight is queued and sent after that answer (before: it was dropped, and the answer overwrote the box).
- Back is 44 px under a coarse pointer (the global control rule) and 40 px otherwise; checked at 320 and 390.
- Closure review (architecture-reviewer): Back and following share one unsaved-save guard (`TxDetailSession.leave`); an apply refused after the details left is told by the snackbar; a carried Undo is dropped once sent or once the line that offered it was replaced (a typed note); clicking the row already shown in the pane does not rebuild it; the list of all payments closes with the details that opened it.
- Checks: unit 109 files, 2191 tests pass (new: following and Back in the pane and the popup, the unsaved-save guard on Back and on the same row, focus return, the note saved on its own row with slow, refused and unreachable answers and several hops, the Undo carried to the snackbar, crossing 1180px). Browser at 320, 390, 820, 1105 and 1440 (Chrome, invented data): one inspector and no second popup, the view starts at the top with the focus on the heading, Back puts the keyboard on the payment it came from, Escape returns it to the list row, the list is not requested again and its scroll is unchanged; Back is 44px under touch emulation at 320 and 390. `layout`, `a11y` and `smoke`: 171 pass. Screenshots before and after: `docs/ui-redesign/evidence/P3-tx-related/` (git-ignored).
- Left as is: after an Undo from the snackbar the Past payments of details already open are not asked again (they read again on the next open); a Back within a millisecond of a note save still in flight to the same row (nothing is lost or changed wrongly: the save finishes after the details are gone, its answer is written into the list, a refusal is told by the snackbar, and text typed meanwhile is sent after it; the only effect is that the note box of a row reopened at once can show the earlier text until it is opened again); the `tx-list.scss` budget warning (6.72 kB of 5 kB, error at 8 kB); a bulk Undo sent after the same row was changed by hand to another value and then back to the applied one (the server checks only that the row still holds the applied value by hand, so it restores the earlier value; the window is the six seconds of the snackbar, or while the line in the open details shows, which a manual change there removes; a row version would close it and is backend scope, not done); the stale Transactions visual baselines (regenerated on CI only, not approved). Not run: NVDA and real touch hardware, and the dropdown keyboard model beyond Escape.
- Crossing 1180px with a related row open keeps that row open; the trail is kept.

## Checks on the build

- Unit at the P3-14 to P3-17 build (superseded by the count under "Related payments"): 2156 tests pass (new: `tx-list-inspector.spec.ts`, `transactions-filters.spec.ts`; `tx-list`, `tx-detail`, `similar-panel`, page specs updated for the new wording).
- Browser (Chrome channel, scratch server, invented data): `layout`, `a11y` (axe, `/transactions` at 390 and 1440, no new findings) and `smoke` pass; T-2 rows at 320 and 390 pass. Extra check at 700, 1000, 1179, 1180 and 1280: no horizontal overflow, no clipped amount; the pane starts at exactly 1180.
- Screenshots (invented data) are in `docs/ui-redesign/evidence/P3-tx-built/` (git-ignored): list, scrolled, inspector, link panel, bulk-apply panel at 320, 390, 820, 1440; filters open and filtered-empty at 320 and 390; the pane at 1000 to 1280.
- Financial totals: no totals code changed; the existing specs for review counts, left-out and transfer marks, bulk apply, undo and manual-category protection pass unchanged.

## Unresolved

- `architecture-reviewer` verdict on the focus model (P3-16): pass with findings. Fixed: the other presentation now opens from the row as last saved (a note saved in the pane no longer shows empty in the popup); popups opened from the pane are not narrow (since replaced by in-place navigation, see "Related payments"); a popup that becomes the pane puts the focus on the pane heading; closing after the row left the filtered list focuses the first row. Left open: when the width is crossed with the history popups (All payments, a past row) open above the row, those popups are not moved (stack order and focus return can be off; rare, a rotated tablet; since then a past row opens in the inspector, and All payments closes with the details that opened it); a note typed within its 0.8 s pause at the instant of crossing can still show the earlier text.
- `tx-list.scss` is 6.72 kB against the 5 kB component-style warning budget (the error limit is 8 kB). It holds the empty, skeleton and pane styles; splitting is possible but was not done.
- A payee with no spaces cannot wrap, so below 400px of list width it ends in an ellipsis after 12 to 14 characters (names with spaces take two lines and pass T-2; the fixture has no such name). Deferred, in `backlog.md`.
- CI found T-2 at 320px failing on 2026-12-05 ("Demo Broadband Services" cut at 13 of 14 characters); fixed in `4b0ab38` by narrower side padding and gap under 340px of list width. Windows validation passed; **Linux CI verification is pending** and is condition C1 of G-TX-B (`4b0ab38` is on `origin/main`; its CI result has not been recorded).
- The `visual` baselines for Transactions (390 and 1440) are stale by design and are regenerated on CI only; not regenerated, not approved here. Push needs the owner (G-PUSH).
- Not exercised: a screen-reader pass (NVDA) on the row buttons, real touch hardware, the keyboard model of an open dropdown inside the pane beyond Esc. Contrast was not re-measured on the build (tokens unchanged from the mockup figures; the new pills and the Review count reuse existing token pairs).
- One `tx-detail`/dashboard spec run failed once under load and passed on rerun with no change; it was not reproduced.

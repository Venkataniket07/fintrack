# Screen-level redesign

Revised 2026-12-01 for D-UI-1 to D-UI-13 ([decisions.md](decisions.md) wins on any conflict). Planning only. Layouts are proposals for the approved direction (C, with A's data rules and B's phone patterns; **dark only**, see [design-directions.md](design-directions.md#8-recommendation-c-with-as-data-rules-and-bs-phone-patterns)). Components named here are specified in [design-system.md](design-system.md); their file homes are in [frontend-architecture.md](frontend-architecture.md).

Evidence: problems marked **SEEN** come from the audit's screenshots in [docs/ui-audit/screens/](../ui-audit/screens/) that I opened; **READ** means I read the template or stylesheet; **AUDIT** means carried from the audit without my checking. Rendered mockups exist only for Dashboard, Transactions and Rules (in [prototypes/](prototypes/index.html)); every other screen below is a **written proposal, not a rendered one**, and is unvalidated visually.

**Approval rule.** The shell, Dashboard, Transactions and Rules need your visual approval of a rendered mockup before they are built, and again once built (P3). The other screens are built from the approved design system without a per-screen mockup (P4); only a significant deviation is escalated. Features that need a backend contract, a write or persisted state are marked **Track F** and listed in [implementation-plan.md](implementation-plan.md#31-which-proposed-features-need-a-backend-contract-a-write-or-persistence); everything not marked Track F is visual and changes no endpoint, model or stored value.

Widths used: **320** (smallest phone), **390** (typical phone), **820** (tablet portrait), **1440** (desktop), with 1920 capped at a 1280px content column.

## 0. Shell, shared by every screen

| | Phone (under 760) | Tablet (760 to 1180) | Desktop (1180 and up) |
|---|---|---|---|
| Navigation | bottom tab bar: Overview, Transactions, Rules, More (sheet holds Recurring, Transfers, People, Accounts, Jobs, Import, Settings, API status) | 64px rail | 64px rail |
| Top bar | command button (search icon), period control moves into the page | command bar, period | command bar, period, Import |
| Content | 16px gutter, one column | 24px gutter, two-up where it fits | 28px gutter, max 1280px |
| Detail | bottom sheet | dialog | inspector pane (Transactions, Jobs, Recurring) |

Files: `app.html`, `app.scss`, `app.ts`, `nav-sheet.ts`, `shared/nav-links.ts`, `shared/api-status.ts`, `shared/icon.ts`, `session-warning.*`, `relogin-dialog.*`, `shared/snackbar.ts`. The `.bare` mode (login and setup) stays: no shell.

Interactions: skip link stays first; the top bar has a command button (P3) and `Ctrl K` opens the full command menu in P5; single-key shortcuts such as `g` then a letter exist only in P5, only while the list has focus, with a Settings switch (D-UI-16, WCAG 2.1.4) and a help dialog; focus moves to `main` on route change (already handled by `tabindex="-1"`).

## 1. Dashboard (priority 1)

- **Primary objective.** In ten seconds: what did I spend this month, is it more or less than usual, and is anything stopping the totals from being right.
- **Existing problems.** Tablet toolbar overflows at 820 (**AUDIT**, likely `flex: none` on `.head-tools`, **READ**). The donut cannot be decoded without its table (**SEEN**). Past-month bars 1.34:1 and 2.24:1 (**MEASURED**), no values, tracked caps. KPIs always show `.00` (**READ**: `whole` is unused). Three import actions on the empty page (**SEEN**). Loading collapses to one card (**AUDIT**, partly mitigated for the subtitle).
- **Information hierarchy.** (1) One sentence of insight plus the hero figure (`Spent in November so far`, then the figure, then "₹6,754.42 less than October. Rent is the largest part. 24 imported rows still need a look before these totals are final."). (2) Three stat tiles: income, invested, left over, each with the percentage of income. (3) Where income went, as one labelled stacked bar. (4) Spends by category as ranked bars with colour key, share and amount. (5) Six-month history with the latest and highest labelled. (6) "Needs you": review, recurring, transfers, each with a count. (7) Statement coverage (already good; keep the per-account bars and the named missing days).
- **Component changes.** `dash-kpis`, `dash-categories`, `dash-trend`, `dash-coverage`, `dash-left-out` rebuilt on `stat`, `ranked-bars`, `stacked-bar`, `bar-chart`, `coverage-bar`. The donut goes and category share becomes ranked horizontal bars, with the income allocation as one stacked bar ([D-UI-9](decisions.md#1-approved)); category colours come from the frontend family table ([design-system.md](design-system.md#4-chart-palettes), D-UI-19). Hero, tiles and chart labels drop `.00` on exact rupees only (D-UI-5); the Dashboard's category totals do too, and every other view keeps two decimals. The Table disclosure under the chart is kept. "Left out" stays visible and in words.
- **Responsive.** 1440: hero, three tiles in a row, then stacked bar, then categories (left) and history (right), then Needs you, then coverage. 820: tiles in a row, categories and history stacked. 390: hero 38px, tiles stacked one per row (a ₹1,35,000.00 tile does not fit two across at 320, measured in the prototype), ranked bars full width, the history chart drawn at its container's width with text that does not shrink (fewer labels, never smaller text), "Needs you" first after the hero on phones. 320: same, no horizontal scroll.
- **Interactions.** Click a category row to open the Transactions list filtered to it (the existing dialog route keeps working); click a bar to select a month; period control is a popover on desktop and a sheet on phone; `Needs you` rows are links.
- **States.** Loading: skeleton hero, tiles, bar rows and a chart frame at the final height. Empty: the dashboard shows the **ghosted layout** with one card "Import your first statement" carrying the single primary button; the header Import button hides. Error 500 and offline: the existing retry states, per card so one failing request does not blank the page.
- **Files.** `pages/dashboard/*` (all `dash-*`, `dashboard.*`, `line-rows`, `line-filter`, `dash-math.ts` stays), `shared/date-range/*`, `shared/money.ts`, `shared/inr.ts`.
- **Risks.** `dash-math.ts` is financial logic with tests; it must not change. The chart template reads a computed model, so only the SVG templates and SCSS move.

## 2. Transactions (priority 2)

- **Objective.** Find a transaction, understand it, fix its category, and clear the review queue.
- **Existing problems.** On a phone the payee, category and account columns collapse to two or three characters (**SEEN**, `10-pop-transactions-mobile.png`); the grid has 228px of fixed tracks (**READ**). The container is declared but no `@container` rule exists (**MEASURED**). The review queue is a chip, not a workflow. No totals for the current filter. Filters take several rows.
- **Hierarchy.** Title and period; chips (All, Spends, Income, **Review 24**); search with an example placeholder; account and category menus; a one-line **filter summary** (count, out, in, net, and "n own-account transfers left out"); the list grouped by day with sticky day headers; on desktop an **inspector** for the selected row.
- **Component changes.** `tx-list` becomes a container-query component (table at 640px or more of list width, two lines below), `tx-detail` becomes the inspector with the category picker and history, `filters` becomes its own component, plus `chip`, `badge` with word, `amount`. Selection is a ring and `aria-current`, never a side bar. **The filter summary is Track F (F3, approved as a separate enhancement in D-UI-6)**: its meaning of "in" and "out" (own-account transfers, suggested transfers the Dashboard still counts, left-out rows) must be defined and validated first (D-UI-15), and it needs a server-computed totals block ([implementation-plan.md](implementation-plan.md#3-track-f-functional-enhancements-and-backend-contracts)). The visual redesign ships without it; the prototype's summary line is illustrative only.
- **Responsive.** 1440: list plus 380px inspector. 820: full-width list, details in a dialog. 390 and 320: two-line rows (payee and amount; category and account), filters collapse to `Filters (n)` plus search, details in a bottom sheet, `Review` and `Transfer` as words. Rendered in prototype A (container-query table, 320 to 1920, no overflow) and C (inspector).
- **Interactions.** `Enter` opens a row and `Esc` closes the inspector. In P5 `J`/`K` move, `C` focuses the category choices and `/` focuses search, active only while the list has focus and never in inputs (D-UI-16). **`R` (mark reviewed) is not planned**: the schema has no reviewed flag, so it would be a new persisted state (D-UI-17). Bulk selection is deferred (Track F, F8) and needs the manual-category rule (a manual choice is never overwritten). A category choice saves on pick, as the transaction popup does today.
- **States.** Loading: skeleton rows with the day header. Empty (no data): import prompt; empty (filtered): say which filters and offer Clear. Error: retry with the code in words. A flagged row says why in words; a left-out row says "Left out of totals".
- **Files.** `pages/transactions/*`, `shared/tx-list/*`, `shared/tx-detail/*`, `shared/similar-panel/*`, `shared/link-panel/*`, `shared/dropdown.ts`, `shared/row-text.ts`, `categories.service.ts`.
- **Risks.** Row semantics (`<button>` rows, `aria-current`; see [design-system.md](design-system.md#59-aria-and-keyboard-patterns)), e2e selectors, the dashboard re-uses `tx-list` inside a dialog (container-query behaviour is why this works).

## 3. Rules (priority 3)

- **Objective.** Understand which rule gave a transaction its category, and change rules safely (draft, preview, run, undo).
- **Existing problems.** At 390 the page scrolls sideways (589 vs 390, **AUDIT**; clipping **SEEN**) and conditions wrap into a ~100px column; raw IDs (`cash_withdrawal`) are shown (**SEEN**); a deliberate "Change copies it into the draft" model is explained in small text.
- **Hierarchy.** Title and one-line explanation ("First match wins. A category you set by hand is never changed."); view chips In use and Draft; a status line (version, rule count, since when, Live, Run rules); then **rules as sentences**: order, "When Narration contains any of credit card, billdesk cc … +4 more, set category to **Credit card bill**", matched count, Change. The internal ID moves into a disclosure.
- **Component changes.** `rule-card` (sentence built from the existing `words(r)`), `condition-summary` with "+n more" that expands, `callout` for "not on this version yet". Editing stays in the existing reactive-form dialog; a sentence-style **editor** is a separate feature track.
- **Responsive.** Same card at every width (it needs no table); at 1440 two columns of cards are optional. The Add rule dialog is a bottom sheet on phones. A rule is shown as a read-only sentence; the sentence **editor** is deferred (D-UI-8, F5) and the existing edit dialog stays.
- **Interactions.** Keyboard: arrow keys between rules, Enter opens Change. Rule preview (`rules/preview/:runId`) and History keep their routes.
- **States.** Empty ("This version has no rules"), draft in progress, running (progress bar and cancel), failed apply, preview with many rows (paged), version mismatch.
- **Files.** `pages/rules/*` (`rules.*`, `rule-dialog.*`, `condition-group.*`, `condition-form.ts`, `preview.*`, `history.*`, `run-progress.*`, `category-dialog.ts`, `_rules-common.scss`).
- **Related, not visual.** The shipped `credit_card_payment` rule includes the word `billpay`, which the audit's fixture saw capture an electricity bill (**SEEN** in the rule list). It is a rules-content review.

## 4. Accounts (priority 4)

- **Objective.** Know each account's balance, statement coverage and whether FinTrack knows whose account it is.
- **Problems.** Long middle-dot meta lines (**SEEN**); the "Is this your name?" prerequisite is buried (**AUDIT**); large dead area on desktop (**SEEN**).
- **Hierarchy.** Account cards (name, bank, last four digits if stored, **balance**, statement coverage bar with the missing days named, balance check pill), then "Needs your answer" (own name) promoted to the top when pending, then Track cash, then Own payees.
- **Components.** `account-card` with a `meta-list` (label/value pairs, not dots), `coverage-bar`, `callout` for the name question, `state-panel`.
- **Responsive.** 1440: two cards per row; 820: two; 390: one, the meta-list becomes two columns of pairs.
- **Interactions.** Account form in a dialog or sheet; the own-name question is answerable inline with Yes or No and Undo.
- **States.** Empty (no accounts: one primary Import), loading skeleton cards, error with retry, "balance does not match" with the first break named.
- **Files.** `pages/accounts/*`, `shared/account-form.*`, `account-dialog.ts`, `own-payees.*`.

## 5. Statement import (priority 5)

- **Objective.** Get a statement in, check it against its running balance, and confirm or undo.
- **Problems.** An action sits in the nav and repeats on the dashboard (**SEEN**). The bad-file error is inline (good). The audit did not reach **PDF and OCR** import or password-protected PDFs.
- **Hierarchy.** One dialog, three steps shown as a stepper: choose (drop zone and account), check (per-file card: bank detected, period, rows new and already imported, **opening, debits, credits, closing and whether the balance matches**), confirm (result with counts and Undo). The balance check is the main result; make it the card's first line.
- **Components.** `dialog-frame` (dialog or sheet), `file-card`, `stepper`, `result-summary`, `callout` (replaces two side-tab styles in `import-card.scss` and `import-dialog.scss`).
- **Responsive.** 1440: wide dialog while checking; 390: full-height sheet, cards stack, long file names wrap with `overflow-wrap: anywhere`.
- **Interactions.** Drag and drop plus a real file input; bank choice when unknown; OCR progress is honest (percent only if the engine reports one); every step has a Back; leaving with unsaved choices asks.
- **States.** Empty, bad file, wrong password, unreadable PDF, layout changed, already imported, **imported with breaks**, running OCR, success, partial, undone.
- **Files.** `pages/imports/*`, `shared/open-import.ts`, `shared/result-dialog.ts`, `shared/dialog-frame.ts`; history in `pages/history/*`.
- **Unreachable in the audit.** PDF and OCR paths, so these states are listed by reading the code and not seen.

## 6. Recurring (priority 6)

- **Objective.** Confirm which repeating payments are real and see what is due or missing this month.
- **Problems.** Eight identical "Score 88 of 100" cards each print four score lines (**SEEN**); the score is correct but the card is too long; middle-dot meta strings.
- **Hierarchy.** Month summary (this month's figures), chips (All, Spends, Income, Investments, **Review n**), the "This month" timeline (expected vs seen), then the review list as a **compact inbox**: payee, amount, schedule ("Monthly, 28th"), score as a small meter with the breakdown behind a disclosure, **Yes, recurring** and **Not recurring**.
- **Components.** `review-row`, `score-meter`, `disclosure`, `selection-bar`. **Accept selected** (checkboxes, none selected by default, Undo toast), not Accept all ([audit-validation.md](audit-validation.md#4-recommendations-to-reject-or-modify)).
- **Responsive.** 1440: rows with the breakdown to the right; 390: the row is payee, amount, schedule on two lines with the two decision buttons below at 44px.
- **Interactions.** Two real buttons per row (Yes, recurring and Not recurring), Undo; single-key `Y` and `N` only under the D-UI-16 rule. The decision never applies by itself. **Accept selected** is Track F (F6): it needs a batch write and an Undo that the current decision API may not offer (unverified).
- **States.** Empty (nothing detected), review empty ("Nothing to review"), error, loading.
- **Files.** `pages/recurring/*` (`recurring.html` is 263 lines), `month-timeline.ts`, `shared/score-fill.ts`.

## 7. Transfers (priority 7)

- **Objective.** Link the two halves of a move between your own accounts so neither distorts your totals.
- **Problems.** Prerequisite chains hidden in copy ("confirm your name on the Accounts page, then find transfers", **AUDIT**); suggestions, confirmed and missed pairs share one skeleton.
- **Hierarchy.** A checklist at the top when blocked (own name set, two or more accounts, statements imported) with links; then tabs Suggested, Confirmed, Possible misses; each pair is a **side-by-side card** (out of account A, into account B, amount, dates, gap in days) with Confirm and Not a transfer.
- **Components.** `pair-card`, `checklist`, `chip` tabs, `possible-misses`.
- **Responsive.** 1440: two columns inside a card; 390: stacked with a connector arrow.
- **Interactions.** Keyboard confirm and reject; Undo; a **never auto-confirm** guarantee (suggested pairs look like suggestions).
- **States.** Blocked (checklist), none suggested, none confirmed, error.
- **Files.** `pages/transfers/*`, `shared/link-panel/*`.
- **Note.** The audit saw no suggested pairs for its own-account transfers and did not diagnose why. That is **functional** ([implementation-plan.md](implementation-plan.md#3-track-f-functional-enhancements-and-backend-contracts)).

## 8. People (priority 8)

- **Objective.** Keep payees tidy and merge duplicates so per-person views are right.
- **Problems.** "May be one" and "Recent links" are jargon (**AUDIT**, unverified by me); the screen is the longest template (413 lines).
- **Hierarchy.** Search, chips (People, May be one → "Possible matches", Recent changes), a person list with rows count and total, and a merge-review inbox.
- **Components.** `person-row`, `merge-review` (side-by-side), `name-matches`, `callout`.
- **Responsive.** 1440: list plus inspector; 390: list, details in a sheet.
- **Interactions.** Merge needs an explicit confirm and Undo; rename inline.
- **States.** Empty, none to review, error.
- **Files.** `pages/people/*` (`people`, `add-person`, `merge-review`, `name-matches`, `party-popup.ts`, `rename-party.ts`, `merge-party.ts`).

## 9. Jobs (priority 9)

- **Objective.** See what the background work is doing and recover from a failure.
- **Problems.** Cramped table padding (**AUDIT**); state is badges only; the detail pane is a separate card.
- **Hierarchy.** Counts (Running, Waiting, Failed, Done) as filter chips, the job list with a progress bar, the detail inspector with attempts, error text, Cancel and Retry. Schedules is a sub-page.
- **Components.** `state-badge` with word and icon, `progress`, `inspector`.
- **Responsive.** 1440: list plus inspector; 390: list with a sheet.
- **States.** Nothing yet, running, retrying with backoff, dead, cancel requested, loading, error. **Not reached in the audit**; designed from the template.
- **Files.** `pages/jobs/*` (`jobs`, `schedules`), `jobs.service.ts`.

## 10. Setup and authentication (priority 10)

- **Objective.** Set a password and log in without anxiety, keep trust high.
- **Problems.** On Setup, the length check runs first, so a short mismatched pair shows only `Use 12 to 256 characters.` in one alert (**READ** `login.ts`; the audit said the mismatch message was missing, which is not the case). The hint "12 to 256 characters" belongs to the field.
- **Hierarchy.** Brand, one heading, the reassurance line ("not sent anywhere else"), fields with visible labels and hints, a single primary button.
- **Components.** `auth-card`, per-field `error` with `aria-invalid` and `aria-describedby`, optional show-password toggle, recovery-code flow in one dialog.
- **Responsive.** Centred 420px card at 390 and above; full-bleed minus 16px at 320.
- **Interactions.** Show both errors at once, focus the first failing field, never block paste, keep the password-manager `autocomplete` values.
- **States.** Wrong password, locked out, offline, recovery code, session expired (re-login dialog), session warning.
- **Files.** `pages/auth/*`, `relogin-dialog.*`, `session-warning.*`, `auth.service.ts`.

## 11. Screens and states the audit missed

| Screen or state | Treatment |
|---|---|
| Session-warning and re-login dialogs | use the `dialog-frame`, focus trapped, countdown announced politely, never auto-submits |
| Rules preview and run progress | table of changes with before and after category and the named rule; progress with cancel; keep route `rules/preview/:runId` |
| Rules History | version list with restore as a draft |
| Import history and detail | the table becomes cards under 760; undo and delete are named confirmations |
| Settings and its dialogs (password, recovery code, restore, sealed backup, session limits, **erase all**) | one settings sheet with sections; erase all requires typing a phrase and names what is deleted |
| People: add person, merge review, party popup | inspector pattern |
| Transaction detail with history and similar-transactions panel | the inspector; history as a list with who and when |
| Date-range popover and dropdown list | sheet on phone; the listbox gets a visible active-option indicator |
| Nav sheet, snackbar, API-offline banner | covered by the shell |
| Info popovers (`app-info`) | a labelled popover, Escape closes, not hover-only |
| Forced-colors and high contrast | tokens and a P6 pass ([design-system.md](design-system.md#7-accessibility-and-motion)); light theme is out of scope (D-UI-3) |
| Axis Bank | no UI change expected; blocked on statements |

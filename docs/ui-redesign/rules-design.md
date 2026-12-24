# Rules mockup (P3-19, gate G-RULES-M)

**Gate status (2026-12-24): G-RULES-M is approved** by the owner after the visual review. The conditions are in section 6. Design only: a local prototype, no application code. Written for the owner, who approves or rejects it at G-RULES-M. All data is invented. The look comes from the built tokens and the shell as built ([design-system.md](design-system.md)). Decisions D-UI-8 (sentences are display only; the edit dialog stays) and F-8 (rules parity tests unchanged) hold.

Prototype: `prototypes/rules/` (local, git-ignored). Rebuild with Node 24: `node build.mjs [name]` after `npm run build` in `frontend/`. Every PNG sits beside its `.html`. 90 views: four widths (1440, 820, 390, 320) for the main screens, 1440 and 390 for states. Phone sheets have a second shot `-end.png` scrolled to the bottom.

Two chips mark what the page cannot do today. **Proposed**: a presentation change on data the API already gives. **Needs new API**: a backend or contract change. A control without a chip uses only what exists. The chips are for review and are not part of the design.

## 1. What exists (investigated, not re-run)

| Area | Behaviour today | Where |
|---|---|---|
| Precedence | The lowest `priority` that matches decides; priorities are unique. The page calls it "Order" and the field "Order (lower runs first)" | `backend/app/rules/README.md`, `rule-form.ts` |
| What the engine does by itself | Manual categories are never proposed a change; a credit no rule took becomes Refund when a refund-eligible expense rule matches it as a debit; a leg of a confirmed transfer with no category (or `fund_transfers`) becomes Self transfer | `rules/engine.py` |
| Rule | `ref` (name), `priority`, `when` (a condition tree), `category`, `refund_eligible`. No per-rule on/off, no note, no counters | `models/rules.ts` |
| Draft | The draft is a whole ruleset (one at a time), not a state of a rule. Per rule the page shows Added, Changed or Removed against the rules in use. Save writes the whole draft with the revision that was read (409 `stale_ruleset`) | `rules.ts`, `ruleset-edit.ts` |
| Create, edit, delete | Add a rule and Edit use the dialog; a rule in use is never edited, Change copies it into the draft; Remove and Put back act on the draft; Discard the draft asks first. No path deletes a rule in use except draft then apply | `rules.html`, `rule-dialog.*` |
| Validation | Name: required, `[a-z0-9._-]` up to 64, unique. Order: whole number, 1 to max, unique. Category: must exist in the draft. Refunds: expense categories only. Condition: server `invalid_ruleset` names the first problem and where, placed beside the field | `rule-form.ts` |
| Preview | Dry run over all stored rows: counts changed, left alone (you set them), category the rules do not have, the most common moves, and, unless too many, every change by row number with its before and after category and the deciding rule. Kept 30 minutes. Amounts and narrations are not listed | `preview.*`, `api/rules.py` |
| Apply | Runs from the preview in one request or a job, counts again first and stops if the number moved (`preview_stale`); activates the draft; reports applied, left alone, changed since the preview, new rows | `preview.*`, `rules_apply.py` |
| Run rules (the label in the app today; renamed "Preview a run" by decision 2026-12-07) | A preview of the rules in use over stored rows (`scope=active`); then the same apply | `rules.ts` |
| History | Each apply and undo, newest first, with changed and left alone; the last 20 applies can be undone; an undo can reactivate the previous version; conflicts (rows changed since) are listed; a stopped run can be continued or undone; earlier versions can be copied into the draft | `history.*` |
| Not on the API | Per-rule match counts; which rules overlap; the transaction behind a changed row (date, narration, amount); a per-rule pause; reordering other than typing numbers | none |

### Findings from reading the code

1. **A sentence can say "any" for an "all".** `describe()` and `nodeValue()` collapse several tests of one field and operator into one row of words whatever the combinator (`asWords` never looks at `all` or `any`). The form can build `all` of two Narration tests, and on reload it reads as a single "has the word a, b" row, which means any. Reading only; no test covers `all`. It would change what a rule matches the next time someone edits and saves it. Needs a unit test first, then a one-line fix, before P3-20 builds sentences on `describe()`. This is the one financial-correctness risk found; it is why the mockup writes "has any of the words" explicitly.
2. **"Run rules" is not a run.** It opens a preview; nothing changes until Apply. Decided 2026-12-07: the button is renamed "Preview a run" (the specs and e2e selectors that use the old label change in the same P3-20 commit); the mockup was rebuilt with the new label and a line under it.
3. **The Preview heading says "the draft would change n transactions"** while listing moves that are "the most common". They do not add up to n unless the remainder is shown; the remainder is derivable on the client (changed minus the listed moves), so the mockup adds one row.
4. **The known `billpay` hazard** (an electricity bill taken as a credit card bill, see [screen-redesign.md](screen-redesign.md) section 3) is the example the mockup uses for precedence and overlap. It is a rules-content question, not a design one.

## 2. Design

**Screen** (`main-*`, `draft-*`): the existing page, with In use and Draft chips and the status line. At 1440 the list sits beside a sticky panel, "How a transaction gets its category". Below 1180px that panel is a disclosure above the list. It is the engine's own four steps in words (manual stays; lowest order first; refund; confirmed transfer), so a reader needs neither the code nor the README.

**Rule card as a sentence.** "When Narration has any of the words cred, billdesk, ccpay, cardpay +4 more, give it [Credit card bill]". Conditions are joined by "and". "+n more" expands in place and is a button with `aria-expanded`. Each card shows its **Order** as a tile first, then "Tried 4th of 15", so precedence reads as a position (the typed number stays the one in the dialog). A heading above the list says: top to bottom, the first rule that matches decides, so a rule above wins over every rule below it. The name, order and refund use go in a Details disclosure.

**Status.** In use: a Live badge and the version line ("Version 4 · 17 categories · 15 rules · since 12 Nov 2026"). Draft: a "Not in use" badge, a three-step line (Edit the draft, Preview, Apply) and, per rule, a mark with a word and a shape: `+ Added`, `~ Changed`, `− Removed` (removed rules are struck through and offer Put back). Colour is never the only carrier. A per-rule pause does not exist; Remove in the draft does the same job and is undoable until applied.

**Create and edit** (`edit-*`, `edit-errors-*`): the existing dialog restyled (wide dialog from 820px, bottom sheet with a sticky footer on phones), same fields and wording, no editing change. One **Proposed** hint under Order: "Tried after 30 bank_charges and before 50 cash_withdrawal", worked out from the draft in the browser. Errors sit beside the field they name, exactly as the API words them. The stale-draft notice has its own view.

**Preview** (`preview-*`): three numbers (would change, left alone because you set them, category the rules don't have), then a sentence that protects manual work: "36 transactions you categorised yourself are not touched." Biggest moves, with the remainder row (**Proposed**); the list of every change (row, was, becomes, decided by) as a table from 820px and as stacked rows on phones. Aggregate-only previews say so. **Confirmation (Proposed)**: Apply opens a dialog or sheet stating how many move, that the ones you set stay, and that the last 20 applies can be undone (`confirm-*`). Today Apply has no confirmation. States: applying with a determinate bar (the API gives rows seen and total), applied, stopped (Continue or undo in History), refused because rows changed since the preview, preview no longer kept, load error.

**History** (`history-*`): the existing table, as stacked rows on phones. Undo asks first and offers "Put the previous version back in use as well". Views: changes drawer, conflicts ("3 not put back"), stopped, running, empty, loading, error.

**States on the Rules page**: loading, error with Retry, no rules in use yet, a version with no rules, stored transactions not on this version (callout), an apply running (progress, See the job, Stop), a failed save (message above the cards), discard confirmation.

**Needs new API (shown only in `proposal-*`, not in the main screens)**
- Per-rule "Decides n of your transactions". Needs a count per rule from the engine over stored rows (a dry run on the rules in use already evaluates every row; it would need to keep the deciding rule per row, not only changed rows, or a separate aggregate).
- Overlap: "Also matches bills_utilities (order 90) for 18 transactions, through the word billpay." Needs the engine to report rows matched by more than one rule, or a rows-per-rule test. A cheaper variant with no backend, "shares the word billpay with bills_utilities", compares keywords in the browser, but it says nothing about real transactions and misses everything that is not an identical word; not recommended on its own.
- Preview rows with the transaction (date, narration, amount, row) instead of the row number. Today's note says amounts and narrations are not listed; whether that is a privacy rule or only a payload choice is for the owner. `GET /api/transactions` has no `ids` filter today.

**Not designed**: dragging or Move up and down. It would fit the existing whole-draft save (swap two orders in one write) with no backend change, but it is a new interaction and D-UI-8 deferred editing. Decision 5.

## 3. Shared callout (the investigation; decision at P3-21)

The "9 stylesheets with note-like rules" are not one thing:
- **`.box` / `.box.bad`** (accent-tint box, red variant): defined in `pages/rules/_rules-common.scss`, redefined `.box.bad` in `jobs.scss` and `history.scss`, a separate `.box` in `relogin-dialog.scss`. Used 11 times: Rules page 1, Preview 2, History 2, rule dialog (as `.notice-box`) 1, Jobs 5. This is a callout.
- **`.notice`**: four green status lines (`_controls.scss`, `auth-form`, `session-limits`, `possible-misses`). These are confirmations, not callouts.
- **`.note`**: accounts, own-payees, relogin, `info.ts` are help text, not callouts.

So one shared callout (tones info, bad, plus ok and warn if wanted; an icon, a bold lead and a sentence; `role="note"` or `alert`) replaces the 11 `.box` uses. They are in Rules and Jobs; Jobs is a P4 screen. Recommendation for P3-21: build it in `shared/`, replace the six Rules sites, leave Jobs for P4-xx. Nothing is built now.

## 4. Validation

Run on every view by the build script, against the built CSS and tokens.

| Check | Result |
|---|---|
| Overflow at 1440, 820, 390, 320 | 0 px on all 90 views |
| Clipped figures (counts, order tile) | none |
| Smallest text | 12px (the type scale's minimum) |
| Tap targets under touch (820 and below) | every button, chip, summary 44px or more; "+n more" and chip-remove links padded to 44px |
| Pointer targets at 1440 | 36px or more |
| Keyboard | Tab order follows the document; every stop shows a 2px ring (no exceptions); dialogs and sheets are the last in order |
| Contrast (lowest, text on its own background) | badges 7.3, secondary text 9.8, hint 9.8, meta 6.3, Draft count 6.0, marks 5.8, Proposed chips 6.7; all at least 4.5 |
| Precedence | on every list the orders rise from the top, and each card says "Tried nth of n" |
| Sentences | every card reads "When … give it …" |
| Figures | on every preview the listed moves plus the remainder equal the headline count; the apply text uses the same number |
| Words | no "dry run", "ruleset", "execute", "priority" on screen; "Preview" is the dry run, "Apply" the write, "Preview a run" the opener, "left alone, you set them" for manual protection |

Not verified: a screen reader pass, forced colours, the 1180px breakpoint region between 820 and 1440, and the real data (long names, rules with many tests, thousands of changes). Several of those belong to the build review.

## 5. Proposed implementation scope (P3-20, P3-21)

P3-20 (rule-card, sentence), changes under `pages/rules/*` only. Prerequisites since 2026-12-07: G-RULES-M, G-SHELL-B, P3-19a (finding 1, below), P3-19b (finding 4 classified) and green CI:
0. Rename the button to "Preview a run" and update the specs and e2e selectors that use the old label.
1. Finding 1 (`all` collapsed to `any`) is no longer a step of P3-20: it is task P3-19a, test first, done before P3-20.
2. `describe()` gives "has any of the words" and "has all of the words"; keep `words()` helpers; specs assert text.
3. `rule-card`: order tile, sentence, "+n more" expander, "Tried nth of n", Details disclosure (name, order, refund use). Change, Edit, Remove, Put back unchanged in behaviour; marks with a word and a shape.
4. Explainer panel (aside at 1180px and up, disclosure below).

P3-21 (restyle): Preview, History, run progress and the dialog on the new pieces; the remainder row; the apply confirmation (Proposed); the shared callout decision (section 3); sticky sheet footer; the order hint in the dialog (Proposed).

Out of scope until decided: per-rule counts, overlap, preview rows with transactions (each needs the API), reordering, per-rule pause (needs a field in the ruleset schema, the engine, the checksum and the parity tests; not proposed).

## 6. Owner decisions (G-RULES-M), recorded 2026-12-07

The owner chose **Option A**: approve the mockup, subject to a visual review of the screens and to the conditions below. G-RULES-M was therefore decided in principle then; **the owner approved it on 2026-12-24** after the visual review below.

1. The mockup (`prototypes/rules/`): Option A, subject to visual review.
2. The three presentation additions marked Proposed (the explainer panel, the apply confirmation, the order hint with the moves remainder): **approved**. Each is UI only.
3. Terminology: the button is **renamed "Preview a run"**. The mockup was rebuilt (90 views, 0 flagged by the self-check).
4. "Needs new API" items: **all deferred to Track F**, in this priority: transactions in the preview, then per-rule match counts, then rule overlap. None is in P3-20 or P3-21.
5. Reordering by Move up and down: **deferred**.
6. The shared callout: **decided at P3-21** as planned; not built earlier.
7. Findings 1 and 4 become two tasks before P3-20:
   - **P3-19a**: the `all` read back as `any` finding is treated as a possible data-integrity defect and is **not assumed confirmed**. A regression test reproduces or refutes it, and it covers serialisation, deserialisation, editing and persistence, the impact on existing rules, and that an unchanged save keeps its matching semantics. No stored rule or record changes without approval.
   - **P3-19b**: decide whether the `billpay` capture is shipped rule content (`credit_card_payment` lists the word in `backend/categories.yaml`) or an engine or precedence defect. It is deferred only if it is a configuration issue. No user rule or record is modified.

**Visual review (2026-12-24), two rounds, spacing only; then approved.** Fixed in the mockup, and P3-20 and P3-21 are to keep them: card content and buttons are inset from the card and rule edges; on phones History sits at the left and Add a rule at the right; page messages and the running-apply card have space below them; chips marking a new API start their own line; Continue and Undo are spaced; "(expense categories only)" is on its own line; the discard question is above its buttons on phones; a button label that does not fit beside its neighbour takes its own line; a dialog note has space above it; the stale-draft notice is one row with Reload at the right.

Note on the pictures: the top bar in the mockup frame reads "Search or jump to…", from the shell mockup. The built shell says "Search payee or note…", and that is what applies (U2 was settled in the build).

# Recurring: investigation, design and contracts (P4-04)

Closed 2026-12-05. Planning and design only; no application code changed, nothing implemented. Mockup (local, invented data, Nov 2026, today = Thu 26 Nov): [prototypes/recurring/](prototypes/recurring/); `build.mjs` renders the PNGs (Node 24, after `npm run build`). Scenario evidence below comes from running the pure functions in `backend/app/recurring.py` on invented dates.

## 1. Task IDs and gates

- Recurring is **P4-04**, prerequisite **G-P3**, which is **not given**. No application work is authorised. P4-04 stays blocked.
- Accept selected and Undo are Track F6 (F6-01 to F6-04), deferred; nothing temporary is built for them.
- P4 is planned without a per-screen mockup; this one was requested by the owner and sits outside the plan.

## 2. Approved decisions (owner, 2026-12-05)

- **Yes, recurring** and **Not recurring** are equal-weight outline buttons. Neither is emphasised.
- **Headline figure:** approved while it stays below the Overview's primary figure. Mockup: 28px (`--ft-type-figure-size`) against the Overview hero at 56px (38px on phones).
- **No inspector pane.** Evidence and score breakdown are inline disclosures.
- **Accept selected and Undo** wait for F6. No bulk accept, no restore of a suggestion, no Undo button.
- **G-P3** is unapproved.

## 2a. Decisions closed (owner, 2026-12-05, second message)

- **Weekly occurrence correction** (defect 2): approved.
- **Paid occurrences show the actual matched transaction amount** (defect 3): approved.
- **Early-payment tolerance** (defect 4): provisionally **5 days**, a named constant (like `GRACE_DAYS`), **subject to `architecture-reviewer`** before it is built.
- **One transaction satisfies at most one expected occurrence.** Matching is one to one; a row that fits two windows goes to the earliest open one.
- **"May have ended"** (defect 6): a series carries the marker after **three consecutive Missed** occurrences. Only Missed counts, and Missed already requires verified statement coverage; **No statement never counts as a miss.** My reading, to confirm at review: a No statement occurrence inside a run ends the run (three misses cannot be claimed across an unknown), so only an unbroken run of three Missed triggers it.
- **No automatic discontinuing.** The marker is a note and a prompt. The series stays confirmed until the owner presses Not recurring.
- **Backend changes are approved for the P4-04 implementation plan**: the month API (section 6) and the matching change in `app/recurring.py`. G-P3 still gates the work.
- **Rows by series:** add a new endpoint **only if existing endpoints cannot do it efficiently.** `GET /api/transactions` already takes `account_id`, `party_id`, `direction` and `limit` (newest first) but no amount filter. Plan: use it with a small `limit` and keep the rows whose amount equals the series' amount; paid occurrences of the month already carry exact `txn_id`s from the month API. Add `GET /api/recurring/{id}/transactions` only if measurement on a copy or fixture shows the client filter hides rows (a payee with many other-amount rows) or the membership rule (confirmed transfers and rows held by another series are excluded) matters to what the person sees. Until then section 6 lists it as conditional.
- **Undo and bulk acceptance** stay deferred to F6.

No Recurring application implementation is authorised.

## 3. What exists (reused, not re-audited)

`recurring.ts`, `recurring.html`, `month-timeline.ts` (pure, tested), `recurring.service.ts`. API: `GET /api/recurring` (series, `expected` occurrences, `score`, `reasons`, `drift_paise`, `invest`; limit 500, `total`), `POST /find`, `POST /{id}/confirm`, `POST /{id}/dismiss`. Already right and kept: the `busyId` lock (one write at a time), `problem` kept per row, `STALE` reload on `unknown_series`, the quiet reload `load(true)`, "Showing n of m" with Show more, the app-wide re-login box (reads retried after login; a refused write is never resent, the page offers its own Retry).

## 4. Financial contracts (what the screen must mean)

**Estimated against settled.** A *settled* amount is one a statement row shows. Every other amount (due, upcoming, missed, no statement) is the series' usual amount and is an **estimate**, marked "est." next to the figure and in the column heading. Estimates are never described as owed or outstanding. A payment at a new amount counts as paid (existing rule) and shows its own amount and the difference from the usual one.

**Which month an occurrence belongs to.** Paid: the date the money moved (cash basis). Expected: its due date. A payment made for last month's due date (a month-end payment shifted into the next month) shows in the month it was paid, labelled "for 30 Nov". Reconciliation is by occurrence, so a series can add two rows to one month; both are real.

**Contribution by frequency** (an occurrence counts only if its date is in the month):

| Frequency | In a month |
|---|---|
| Weekly | every payment dated in the month, 4 or 5 |
| Monthly | 1 (the month's last day when the due day is longer) |
| Quarterly, half-yearly | 1 in its month, else none ("Not due this month") |
| Yearly | 1 in its month, else none |

**Groups.** Spending (debit, not investment), Investments (`invest`), Money in (credit). The headline adds Spending and Investments ("Going out"); Money in is its own group, never added to money out. A filter chip narrows the summary, the timeline and the list together, so a filtered view never shows another group's money.

**Reconciliation.** Per group: five states sum to the group total, in integer paise. Headline: settled + still expected (due and upcoming) + not confirmed paid (missed and no statement) = month total. Timeline rows of a group sum to its total. The mockup build throws, and the rendered page is checked, if any of these fails.

**States** (mutually exclusive, one per occurrence):

| State | Rule |
|---|---|
| Paid | a statement row matches it |
| Due | its window has opened (the due day, or the first of the month when the day varies) and today is inside it; includes today |
| Upcoming | its window opens after today |
| Missed | past its end plus 5 grace days, **and** statements cover every day of the window, and no row matches |
| No statement | past its end plus grace, and some day of the window is not covered |

Late, early and variable cases (matching tolerances):
- *Late:* a row up to 3 days after a fixed due day fits (weekend shift). Later is allowed by series membership but shows as paid with its true date ("14 Nov, 2 days after the 12th"); it is a note, not a state.
- *Early:* today a row before the window is not matched (defect 4). Proposed tolerance below.
- *Variable amount:* a series is exact-amount. A different amount is `drift`, paid at its own value. Groups whose amounts change within 20% exist (`possible_misses`) but have no API or screen; kept in the backlog, not designed here.
- *Partial coverage:* never Missed; counted in "not confirmed paid"; the summary names the account and date.

## 5. Confirmed defects

Each was reproduced by running `occurrences`, `timing` or `detect` on invented dates, or read in the code. Dates are invented.

| # | Defect | Root cause | Affects | Proposed correction | Regression tests |
|---|---|---|---|---|---|
| 1 | Confirmed row says "1 missed" where the timeline says "No statement" | `timing().missed` ignores coverage; the template prints `s.missed` | `SeriesOut.missed`, `recurring.html` | Show counts from occurrence states (`count()` already does). Keep `missed` for existing callers, document it as not coverage-aware | frontend spec: series whose only past payment is uncovered shows "not checked", never "missed"; service test over the same |
| 2 | Weekly series undercount: last paid Thu 19 Nov, today 26 Nov gives `[19 paid, 26 due]`; 5 and 12 Nov are absent | `occurrences` starts at the last payment, so earlier paid dates of the month are not listed | `expected`, `monthItems`, summary, Paid count | Build a month's occurrences from the series' own rows (paid) plus projected ones after the last row | core test: weekly fixture, month holds 4 or 5 rows, paid + due counts match; month boundary 1 and 31 |
| 3 | Paid rows show the series' usual amount, not what the bank took | an occurrence has no amount; `monthItems` uses `expected_amount_paise` | `ExpectedOut`, `monthItems`, summary | Paid occurrence carries `txn_id` and `amount_paise` | API test: paid amount equals the row; drifted payment equals the other row |
| 4 | False "missed" after an early payment on a varying-day series: paid 31 Dec for January, today 8 Feb gives `Jan 31 missed` | matching is by rebasing on the latest row; only late rows (not early) fit a window | `occurrences`, `timing`, `missed_check` | Match each row to the nearest open window, early by up to 5 days (mirrors `GRACE_DAYS`), once. Tolerance 5 days (approved provisionally, section 2a); `architecture-reviewer` before build | core test: early row matches the next window; two rows never match one window; Dec to Jan and Feb 28/29 |
| 5 | Month-end payment shifted into the next month shows twice in that month (31st, paid 2 Dec: `[2 Dec paid, 31 Dec upcoming]`) with nothing saying the first was for November | month assignment by date only | `monthItems` | Occurrence carries `for_due` (its due date); the row says "for 30 Nov"; contract in section 4 | core and frontend tests for 29th to 31st due days across Feb and year end |
| 6 | An inactive series lists every missed period (weekly since 2020: 317 entries; monthly: 74) | loops append one entry per missed period without a cap | `GET /api/recurring` payload size, timeline | The month API returns only the selected month; after three consecutive Missed (never No statement), mark the series "May have ended" and offer Not recurring; never discontinue it by itself (section 2a) | core test: payload size bounded; marker at the third miss |
| 7 | The summary ignores the chips, so Spends can show a figure that includes a SIP and income can look absent | `figures` is computed from all items, `month` from the filtered ones | `recurring.ts` | Compute figures per group and let the chip choose (section 4) | frontend spec: each chip's totals equal its group's rows |
| 8 | A failed background reload is silent: the page keeps old data and says nothing | `load(true)` ignores `error` | `recurring.service.ts` | `stale` signal with the time of the last good load; banner with Retry; keep the data | service spec: quiet failure sets stale, success clears it |
| 9 | Totals use only the loaded page; confirmed series come after suggestions, so over 500 suggestions hide every confirmed one | client-side sums over `svc.items()`; order suggested, confirmed, dismissed | summary, "n of m" | Month figures computed by the server over all confirmed series; the notice stays for the list | API test: totals equal the sum over all, with 501 suggestions |
| 10 | Two same-amount payments in one month are accepted as one monthly series (`MAX_PER_PERIOD = 2`), so "paid" can exceed "expected" | by design in detection | counts per month | Show "2 paid, 1 expected" with a note "an extra payment"; never hide it | core test: month count 2 of 1 |

Not defects, noted: a series is keyed by exact amount, so a changed amount starts a new suggestion after three payments (the mockup keeps that sentence); a frequency change likewise starts a new series and the old one then shows missed and, per defect 6, "may have ended"; deciding a series twice the same way changes nothing; recurring income is a group like any other, labelled Received.

## 6. Proposed API changes (not built; owner approval needed, backend scope)

- `GET /api/recurring/month?month=YYYY-MM`: for every confirmed series, its occurrences in that month, each `{date, for_due, state, txn_id | null, amount_paise | null, expected_amount_paise}`, plus per-group totals in paise. Replaces client-side summing (defects 2, 3, 5, 6, 9). Month defaults to today's; the page keeps only today's month until a month picker is approved.
- Conditional, see section 2a: `GET /api/recurring/{id}/transactions?limit=`, the series' own rows. First choice is the existing `GET /api/transactions?account_id&party_id&direction&limit` with a client-side amount filter.
- `POST` shapes unchanged: confirm and dismiss keep their semantics; no restore endpoint, no batch endpoint (F6).
- Matching change for defect 4 is in `app/recurring.py` (pure), behind its own tests.

## 7. Proposed frontend changes (P4-04, after G-P3)

- New `month-timeline.ts` inputs: per-occurrence items, groups, per-group `monthFigures`; the five-state tally stays and is checked to sum.
- Summary: four terms (settled, still expected, not confirmed paid, month total), a coverage note, and the three group lists; follows the chip; hidden on Review.
- Confirmed row: name, schedule, "usually ₹x" (expected, not a debit), next date ("about" when the day varies), "This month: n of m paid", status badge, the two disclosures, existing "Not recurring"; weekly series show every date.
- Review row: narration (two lines), direction word ("Money out" / "Money in"), amount, score meter, "Why this score", "Show the rows (n)", the two equal buttons. A row's pending state disables every row's buttons (the existing `busyId` lock) and the pressed one reads "Saving…"; a failed write keeps the row, says "Could not save. Nothing was changed.", and offers Try again.
- Disclosures are buttons with `aria-expanded` and `aria-controls`. Focus returns to the section heading after a decision (existing).
- Navigation during a pending read: cancel on leave (existing `unsubscribe`); during a pending write: the request finishes, the snackbar tells the result.

## 8. Mockup revision and validation

Revised only where a decision or a correctness rule required it: the summary (terms, est., groups, coverage note), per-occurrence timeline (weekly), confirmed rows (month line, evidence), review rows (narration, direction, rows disclosure), and new states: filtered Spends and Investments, background refresh, refresh failed, write pending, write failed, session ended, partial list (500 cap).

Checked on 32 renders (1440, 820, 390, 320 for the two main views; 1440 and 390 for the rest): no horizontal overflow; no clipped amount; smallest text 12px; 44px taps at 820 and below (links included); no duplicate ids and every `aria-controls` resolves; Tab walks every control in document order with a 2px ring (the dialog's focus trap is the app's existing component, not re-tested); lowest contrast 5.8:1 (badges); rendered group, headline and timeline figures reconcile in paise. Not done here: screen reader, real touch, and the build itself.

## 9. Acceptance criteria for P4-04 (when G-P3 is given)

1. Every figure follows section 4; settled and estimated amounts are never mixed unlabelled; no estimate is called owed.
2. Defects 1 to 10 are fixed with their tests. Defect 4 is built only after the architecture review; the tolerance is a constant, 5 days. Defect 6 marks only; nothing is discontinued automatically.
3. States are mutually exclusive; Missed never appears where a statement does not cover the window.
4. Chips narrow summary, timeline and list together; Review shows only questions.
5. The 500 cap, "Showing n of m" and Show more are kept; totals do not depend on loaded pages.
6. Loading, background refresh, refresh failed, empty list, empty review, missing coverage, failed read and retry, failed write and retry, duplicate-press lock, session ended: each has a state and a test.
7. A decision never applies by itself; no Undo, restore or bulk accept exists.
8. Per-screen checklist (`acceptance-criteria.md` section 9) at 390, 820, 1440; module README and CHANGELOG updated.

## 10. Deferred (Track F6) and open points

- **F6:** Accept selected, a real Undo, restoring a suggestion. Needs an API (a status cannot go back to suggested today).
- **Still open:** whether a month picker is wanted at all; the `architecture-reviewer` verdict on the 5-day tolerance and on the one-to-one matching; whether a No statement occurrence ends a miss run (section 2a reading).
- **Uncertain:** how Money in is presented on the Overview, so the "Going out" headline here may need the same wording; the unbuilt `ui/` primitives (P3-06) that chips, badges and amounts should use; `possible_misses` has no screen.
- **Dependencies:** G-P3 (Rules P3-19 to P3-22, baselines P3-24a and P3-24b, milestone review P3-25).

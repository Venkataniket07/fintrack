# Dashboard review: design refinement, financial correctness, states (P3-05)

Revises [dashboard-design.md](dashboard-design.md) after the mockup was approved in principle. **Nothing in the app was changed.** The code I had started on the Dashboard was set aside (`git stash`, "dashboard implementation WIP") and the working tree holds no application changes. The review read code, tests and docs only; the real database was not opened. Findings below were traced in code by a read-only pass and the load-bearing ones were re-checked by hand (`services/reports.py` `_side`, `repo/reports.py` `pending_links`, `dash-math.ts` `previousPeriod`, `splitOf`, `trendMonths`, `coverage.py` `build`). Mockups: `docs/ui-redesign/prototypes/dashboard/v2/` (local, git-ignored; `build2.mjs` regenerates them). Status: **waiting for visual approval**.

## 1. Visual refinements (all in `v2-*.png`)

| Request | Change | Check |
|---|---|---|
| Keep desktop | Layout, shell, tokens and type unchanged (`v2-1440`). | |
| Summary before Needs you on tablet and phone | Order is hero, income strip, Needs you. Desktop keeps Needs you beside the hero. | `v2-820`, `v2-390` |
| Less phone scrolling | Categories show the largest five lines and "Show all n lines". **Left out** and **Statements imported** are collapsed disclosures (a button with `aria-expanded`) whose header carries the count and total, for example "3 lines · ₹70,200.00 not counted" and "1 of 3 accounts complete · 2 with gaps". Desktop stays open. | 390px page 3,159px to 2,342px (-26%); 820px 2,417px to 1,878px (-22%). `v2-390-expanded` shows all open (3,557px). |
| No duplicate heading on a phone | The top bar already names the page. The page's `<h1>` stays in the document (visually hidden) and the information button moves to the end of the filter row. | `v2-390` |
| No skeletons in the empty page | The permanent empty state is one card with one action. Skeletons remain only for loading. | `state-empty-first-*` |
| Incomplete coverage near the figure | Under the headline figure: "Not complete: no statement for HDFC 12–14 Nov and Demo Credit Card the whole range. Spends on those days are missing. See statements". Shown when any account in the range has a missing day; no new data (`summary.coverage[].missing`). The Needs you row with the Import action stays. | `v2-*`, `state-partial-1440` |
| Terminology | See section 2. The mockups already use the recommended words. | |

## 2. Terminology (counts are user-visible strings in `frontend/src/app`, specs excluded)

| Concept | Words in use today | Recommendation |
|---|---|---|
| Debits counted as spending | "Spends" (tabs, titles, 11), "Spent" (people, hero sentence), "Spending" (rules dialog) | Figure label **Spends**; verbs only in prose. Hero label "Spends · Nov 2026". |
| Not categorised | "Untagged" (dashboard, transactions filter, list, detail), "No category" (rules history and preview) | Label **Untagged**; prose "has no category". Rules pages to "Untagged" when touched. |
| Matcher's pairs | "Possible transfers" (dashboard), "Suggested transfers" (Transfers page, settings, API docs) | **Suggested transfers** everywhere. The Transfers page already uses it with Confirmed and Rejected. |
| Confirmed pairs | "Moved between your own accounts" (dashboard), "Confirmed transfers" (Transfers page, API excluded line) | Line label **Confirmed transfers**, note "money moved between your own accounts". |
| Money put in | "Invested" (tab, tile), "Investment history" (chart), "Investments" (nav and categories) | Amount: **Invested**; chart "Invested by month". "Investments" stays the category and page noun. |
| Leftover | "Left over", "Over income" | Keep. Do not use "savings" (an account kind) or "surplus". |
| Standing payments | "Recurring" (nav, page) | **Recurring payments** in Needs you (the first draft said "repeating"). |
| Dashboard | "Dashboard" (route, title), "Overview" (rail) | **Overview**; route stays `/dashboard`. |

## 3. Financial correctness

Current behaviour is documented first. **Nothing here changes how a total is calculated;** each item is either a wording or presentation change or a decision for you.

| # | Topic | Current behaviour (source) | Issue | Treatment in the mockups | Needs |
|---|---|---|---|---|---|
| 1 | Partial vs full month | A month so far is compared with the **same days** of the month before: 1–27 Nov against 1–27 Oct; a whole month against the whole month (`dash-math.ts previousPeriod`). The chart average uses whole months only. | 1–30 Mar is compared with all of Feb (28 days): different lengths, and the label shows no day count. | Label states the period ("vs 1–27 Oct"). | D-DASH-5 (wording) |
| 2 | Statement coverage | From each active import's **period dates** (statement header, else first and last row), merged per account; two statements with a gap between them count as covered when the closing and opening balances are equal (`coverage.py build`, `repo/imports.py`). Accounts with no import miss the whole range. Savings, current and card accounts only. | `last_covered` is in the API and unused. No test for transactions that exist while the import has no period. | Incomplete warning near the figure; empty-period state says when the last statement ended. | none (frontend only) |
| 3 | Suggested transfers | Both legs stay in the totals (debit in spends, credit in income) under whatever category each has, until confirmed; then both leave the totals and show as "Confirmed transfers". Each line carries `pending_paise`. The `pending` block counts a **link** once if either leg is in the range, whatever its category (`repo/reports.py pending_links`). | The sentence "X of it is n possible transfers" uses the `pending` amount as if it were part of spends. It can be larger: a link with only its credit in the range, or with legs in an excluded category, counts there and not in any spend line. | See D-DASH-1. | D-DASH-1 |
| 4 | Credit card | `credit_card_payment` is spend (`categories.yaml`, tests `test_a_credit_card_bill_is_spend`). Card statements can be imported. A credit on a card account is income unless linked. | With a bank statement and a card statement both imported and no confirmed link, the same money is counted twice (card purchases and the bank's bill payment), and the card-side repayment counts as income. The matcher needs own-name or account-number evidence, so CRED or BillDesk payments are rarely suggested. A test comment says card statements are not imported: stale. | The first mockup's Left-out card listed "Credit card bill" as left out. **That was wrong** (invented example) and is removed; the line is a spend. | D-DASH-6 |
| 5 | Account filter | Every query adds the account. A confirmed leg in the account is excluded; the other account's leg is not in the data. Suggested legs stay in lines; `pending` counts a link when this account's leg is in range. Coverage and the excluded block follow the filter. | "Confirmed transfers" then shows one side only. No test for confirmed transfers under a filter. | Proposed, not drawn: the note says "this account's side" while a filter is on. | D-DASH-7 (wording) |
| 6 | Redemptions | Debits in an investment category are invested, credits are redeemed. Redeemed is **never income**, never netted from invested, and ignored by Left over. Shown only as "Taken out of investments". | A month with a large redemption and no salary reads "no income". Net investment is never shown. | Line kept in Left out. | none |
| 7 | Negative surplus and no income | `splitOf`: no income means no split. Over income means the third part is the excess and shares are of **what went out**. | Over income: 83.8 % + 16.2 % + 12.6 % = **112.6 %**. | `state-negative-1440` (current behaviour plus a sentence), `state-zero-income-1440`. | D-DASH-2 |
| 8 | Missing vs zero | `/reports/monthly` returns every month in the range with zeros and no coverage flag. The chart, its "lowest" sentence and the average treat a month without statements as ₹0. The previous period loads its own `coverage` but nothing reads it. | A gap looks like a real zero month, and the comparison with it reads "more than October". | `state-partial-1440` shows a hatched "none" bar and a legend line. Proposed, not drawn: "(incomplete)" after a delta against a period that has gaps. | D-DASH-4 |
| 9 | Category bars | Lines are sums of positive paise and are never netted with refunds (a refund is income). The suggested-transfer part is taken out of each line and shown apart; rows add to the total. `share()` rounds each row to one decimal. | Shares can add to 99.9 or 100.1. Bars are scaled to the largest line, so bar length is not the percentage. A credit set by hand to an expense category shows as income under that name. | One decimal kept. Bars labelled by share, not by length. | none |

### Decisions for you

- **D-DASH-1, hero sentence.** Proposed (frontend only): "(₹5,200) are still counted" uses the spend-side pending amount, the sum of the lines' `pending_paise` (the amount the category list already shows as "Suggested transfers"). Needs you keeps the link amount and says "are in your totals until you decide". Impact: the two figures can differ, and each says what it counts. No total changes.
- **D-DASH-2, over-income shares.** Options: (a) keep, with the sentence shown; (b) show spends and invested as a share of income (95.9 % and 18.5 %) and the excess as "14.4 % over income", so every month reads against the same base; (c) hide shares while over. Recommend (b). Impact: `splitOf` and its tests change; the bar and tiles do not.
- **D-DASH-3, zero income.** Left over reads "—" with "Needs income in this range"; the bar becomes a sentence; spends and invested still show. Presentation only.
- **D-DASH-4, missing data.** Option A, frontend only: mark a delta "incomplete" when the previous period has gaps, and the current month through the coverage card. Option B, small additive API change: a `coverage` count (days covered, days missing across accounts) on each `/reports/monthly` row, derived with the existing `coverage.build`, so the chart can hatch a month with no statements. Recommend A in this phase and B as a follow-up.
- **D-DASH-5, partial comparison label.** Show the day counts when they differ ("1–30 Mar vs 1–28 Feb, 28 days"). Wording only.
- **D-DASH-6, credit card.** Recommend only a frontend hint now: when the spends include a "Credit card bill" line and a card account exists, Needs you says it is counted as spend until linked to the card account. Fixing the double count belongs to the matcher and rules, a separate phase. Also correct the stale test comment.
- **D-DASH-7, filtered transfers.** Wording only (see item 5); a test for confirmed transfers under an account filter is recommended.

## 4. States (all rendered)

| State | Design | Image |
|---|---|---|
| API failure | A page alert with the code in words and Retry; the cards keep what they had. A failing months request is a note inside its own card with its own Retry. | `state-error-1440`, `-390` |
| Nothing imported | One card, one action, no skeletons. | `state-empty-first-*` |
| Empty selected range | "Nothing recorded for 1–5 Dec 2026. Your latest statement ends on 27 Nov", with "Show Nov 2026" and Import; Left out is hidden; Statements shows the gap. Uses `last_covered`, which the API already sends. | `state-empty-period-*` |
| Negative surplus | Tile "Over income", red excess segment, sentence "Spends and investments were ₹19,500.00 more than income, so the shares are of what went out." | `state-negative-1440` |
| Zero income, with spends | See D-DASH-3. | `state-zero-income-1440` |
| Nothing to do | Needs you reads "All clear" with the reason. | `state-clear-1440` |
| Large amounts | An amount is never cut. The hero steps down in fixed sizes on a phone by length (38, then 32 from 15 characters, then 28 from 18); a tile whose figure is 13 characters or more stacks its figure under its label; the chart label stays inside the chart. Measured at 390 and 320 with a spend of ₹1,23,45,67,890.50 and an income of ₹9,87,65,43,210: no horizontal overflow. This is a **deviation** from "never shrink an amount to fit" and needs your approval, because the alternative is clipping. | `state-large-390`, `-320` |
| Many categories and accounts | Other lists its first ten lines, then "Show 23 more"; accounts with gaps are listed and the complete ones fold into "9 accounts with every day covered". | `state-many-1440` |
| Partial data | Warning near the figure, hatched month, per-account coverage. | `state-partial-1440` |

## 5. Future enhancements (not built; feasibility only)

| Idea | What exists | Gap | Scope advice |
|---|---|---|---|
| Latest known balances | `GET /api/accounts` already returns `snapshot` (latest observed balance, date, source) and `statements.behind`. Balances are observed, never computed. | None for the API. Needs a rule for what "total" means when an account has no snapshot or the snapshots differ in date. | Small; a per-account list with "as of" dates, no grand total unless dates agree. |
| Monthly savings rate | Income, spends and invested per month are in `/reports/monthly`. | Left over includes unconfirmed transfers on both sides and ignores redemptions (items 3 and 6), so the rate is only as good as the transfers are confirmed. | Define it as Left over ÷ Income, and show it only when income is above zero and the month has no coverage gap. |
| Upcoming recurring payments | `GET /api/recurring` returns `next_due`, cadence, expected amount, drift and missed. | A forecast must exclude dismissed and missed series and say "expected, not booked". | Medium; a list of the next seven days, never added into any total. |
| Month-over-month by category | Both summaries carry category lines; the previous one is already loaded. | Partial-month comparison (item 1), categories that exist in one period only, and the Other grouping. | Frontend only; show the largest three changes with the periods stated. |

## 6. Calculation definitions used by the Dashboard

- **Spends** = debits in categories that are not left out, not investments and not in a confirmed transfer, **including** debits that are legs of suggested transfers.
- **Income** = the credits of the same kind, including refunds and suggested-transfer credits.
- **Invested** = debits in investment categories. **Redeemed** = credits there; never income.
- **Left over** = Income − Spends − Invested; **Over income** is its absolute value when negative.
- **Suggested transfers (spend side)** = the sum of `pending_paise` on expense lines; **Suggested transfers (links)** = `pending.amount_paise`, once per link.
- **Complete** = every day of the range lies inside a merged statement period of the account.
- **Previous period** = see item 1.

## 7. Components affected and recommended scope

Unchanged from [dashboard-design.md](dashboard-design.md), plus: hero gains the incomplete line and uses the spend-side pending amount; Needs you gains the card hint (D-DASH-6) and the "All clear" state; `dash-kpis` gains the zero-income and over-income states; categories gain the five-line collapse on narrow containers; Left out and Statements become disclosures on narrow containers (a shared `disclosure` used by two cards, so one small component); the chart gains the hatched unknown month only with D-DASH-4 option B. **Recommended scope for P3-06:** everything in sections 1 and 4 plus D-DASH-1, 3, 5, 7 and the wording in section 2, and D-DASH-4 option A. **Not in this phase:** D-DASH-2 until you choose, D-DASH-4 option B, D-DASH-6's fix, and everything in section 5. No API change is needed for the recommended scope.

## 8. Pending

- The twelve visual baselines on `main` predate the shell and the Dashboard; the CI `visual` job fails until they are regenerated with the manual `ui-baselines` workflow, reviewed image by image and committed once. Not touched here.
- Nothing is pushed.

# Dashboard redesign (P3-05)

> Revised by [dashboard-review.md](dashboard-review.md): section order on tablet and phone, collapsed cards, the incomplete-coverage line, terminology (Suggested transfers, Confirmed transfers, Untagged, Recurring payments) and the financial findings. Where they differ, the review wins. The "Credit card bill" example in the Left-out card was wrong and is gone.

Mockup for approval. Rendered at 1440, 820 and 390, with loading and empty states, from the built tokens and the approved shell. Local files in `docs/ui-redesign/prototypes/dashboard/` (git-ignored; `build.mjs` regenerates them). All figures are invented. Nothing in the app has changed. Status: **waiting for visual approval (G-DASH-M)**.

## What the page is for
In ten seconds: what did I spend, is that more or less than usual, and is anything stopping the totals from being right. Everything shown comes from data the page already loads.

## Layout and hierarchy
1. **Hero:** the one headline figure (Plex Serif, 56px, 38px under 480), the period it covers, and one sentence: change against the period before, the largest category, and the possible transfers still counted in spends.
2. **Needs you** (desktop: beside the hero; phone: straight after it). One row per thing that waits, with a count, an amount where there is one, and one action. Rows appear only when their count is above zero; with none the card says "Nothing needs you".
3. **Income strip:** Income, Invested and Left over with the change against the period before and the share of income, and under them the existing "where income went" bar (spends, invested, left over). One card, three columns separated by hairlines; on a phone, three rows.
4. **Spends by category:** ranked horizontal bars (name, bar, share, amount), colours from the category families (D-UI-19); Spends, Income and Invested are a segmented control inside this card and also drive the month chart. Untagged and the waiting transfers are rows of their own. Bars are scaled to the largest row. **Other** (the categories beyond the largest seven) is a disclosure: it expands in place into its own rows, as today (`dash-categories` already does this), each row keeps its family colour and opens its transactions, and a "Show fewer" button groups them again. Shares under 1% read "<1%" (`dashboard-1440-other-open.png`, `dashboard-390-other-open.png`).
5. **Spends by month:** six months, the current one gold and labelled "so far", past months neutral, a dashed average of the full months in the legend, every bar labelled when the labels fit and otherwise the latest first and the highest. Drawn at the container's width with 12px text (R-2).
6. **Left out of these totals** and **Statements imported:** kept as they are, restyled.

Desktop is two columns (7:5); under the tablet breakpoint everything is one column in the order hero, Needs you, income strip, categories, months, left out, statements.

## Decisions to confirm
- **Title is "Overview"**, to match the rail and the bottom bar (the page says "Dashboard" today; the route stays `/dashboard`).
- **The page's own Import button goes**; the top bar has one. The empty page keeps the card's button, so two import actions show there (top bar and card).
- **The kind tabs become a segmented control** in the category card, and the three tiles are no longer the tabs. Income and Invested lists work as today.
- **"Possible transfers" and "Untagged spends" move from the Left-out card into Needs you** (with the actions "Review" and "Set categories"), so each appears once. Left out keeps only what is excluded.
- **Controls on this page use the 10px control radius** of the shell. Pages not yet redone keep pills until P4, so the shape differs between them.
- **Whole rupees** on the hero, tiles, category totals and chart labels only where the amount is exact (D-UI-5); decimals appear otherwise and on the Left-out and Statements cards.
- The category swatches use the provisional families; refine here if you want.

## Components
New, only what this page needs, in `pages/dashboard/` unless a second page uses it: hero, needs-you list, income strip, ranked bars, month chart (replaces `dash-trend`), segmented control. Reused and restyled: `dash-left-out`, `dash-coverage`, `app-info`, `app-date-range`, the account select, `app-empty-state`, skeletons. The donut and the KPI tab ink in `dash-kpis` / `dash-categories` are removed. `dash-math.ts` (`splitOf`, `previousPeriod`, `trendWindow`, `coverageBars`) is not touched.

## Data
No API, model or schema change. Needs you reads: `summary.expense.lines` (the `key: null` line is untagged), `summary.pending`, `WaitingService.counts` (recurring, people; already loaded by the shell) and `summary.coverage[].missing`. The income strip reads income, invested and the previous summary; Left over is `splitOf`'s third part. The chart reads `/reports/monthly` as today. Edge cases kept: no income gives no bar ("No income in this range"), spends above income gives "Over income" and the shares are of what went out.

## Functional implications
- Category totals, deltas and the month rows are unchanged; only presentation moves. The click-through from a category row, a month bar and a left-out line to the filtered transactions stays.
- Needs you adds links (Transfers with `status=suggested`, Recurring, People, the import dialog), all existing destinations.
- The existing account select and date picker stay in the page (no shared period state yet).
- Page tests that find elements by class (`dash-kpis`, `dash-categories`, `dash-trend`) change with the components; `dash-math` tests do not.

## Pending: CI visual baselines
The 12 baselines on `main` were made before the shell and will not match it, so the `visual` job fails on CI until they are regenerated. They are not touched here. After the shell and the Dashboard are approved: run the manual `ui-baselines` workflow, download its artifact, review every image, then commit the ones you accept in one commit.

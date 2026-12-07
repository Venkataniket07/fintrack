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


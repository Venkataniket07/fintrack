# UI redesign backlog

Findings that are not part of an approved phase. Nothing here is scheduled.

## Account lifecycle metadata and applicability-aware statement coverage

**Problem.** Statement coverage (`coverage.uncovered`, the summary's `coverage`, the monthly `coverage`) treats every day before an account's first statement as a missing day. An account opened in August, or one that was closed, makes earlier or later months `partial` for the whole page, and the warning near the headline figure then says statements are missing that never existed.

**Not to do.** Infer an opening date from the first imported statement (a user may simply not have imported the older ones, and that is a real gap), or add a migration as a side effect of a page redesign.

**Proposed.** An explicit, user-entered opened and closed date on an account (schema migration, accounts page field, API), and coverage that counts only the days an account was open. Decide then how a closed account with later statements, and an account with no dates, are shown. Affects the callers of `backend/app/coverage.py` (`services/reports.py`, `services/recurring.py`, `services/history.py`), the accounts API and page, and the Dashboard's warning and statements card.

**Until then.** Documented as a known limitation in [dashboard-review.md](dashboard-review.md) section 9.

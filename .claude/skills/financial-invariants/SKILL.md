---
name: financial-invariants
description: Use before changing anything that assigns categories, computes report totals, moves money between groups, or writes transactions in FinTrack. Lists the rules a change must not break.
---

# FinTrack financial invariants

Check each one before and after a change that touches categories, reports, transfers or imports.

- Money is integer paise. No floats, no rounding, in code, SQL or JSON.
- A manual category (`category_source = 'manual'`) is never overwritten by a rules run, an apply, an undo or a job. `repo/transactions.set_categories` enforces it in SQL; do not bypass it.
- Suggestions (transfers, categories, recurring, people) are never applied by themselves. A person confirms.
- Every row is in exactly one report place: income, expense, invested, redeemed, excluded or unknown category. A row whose category key is not in the active rules is "unknown" and in no total. `tests/api/test_totals_invariant.py` pins this.
- Category `kind` and `exclude_from_spend` decide the report side (`reports._side`). Changing a category's kind moves totals; say so.
- `self_transfer` only replaces a key that is None or `fund_transfers`.
- The rules engine's results for an unchanged ruleset do not change: `tests/core/test_rules_parity.py` holds the recorded corpus. A deliberate difference means the corpus is regenerated in its own commit, with the reason.
- Writes over several rows go through `repo.db.transaction()`. No raw `BEGIN`.
- Migrations are additive and never edited once shipped. Old code refuses a newer `user_version`, so a migration is not reversible by running old code.
- Real statements and personal data never enter tests, fixtures, docs, logs or commits. Do not open the real database.

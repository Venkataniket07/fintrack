import pandas as pd

from app import checks


def df(rows):
    return pd.DataFrame(rows, columns=["txn_date", "description", "debit", "credit", "balance"])


GOOD = [("2026-07-01", "a", 100, 0, 900), ("2026-07-02", "b", 0, 50, 950), ("2026-07-03", "c", 200, 0, 750)]


def test_clean_ascending_and_descending():
    assert checks.balance_breaks(df(GOOD)) == []
    assert checks.balance_breaks(df(GOOD[::-1]).reset_index(drop=True)) == []


def test_detects_break():
    bad = [GOOD[0], ("2026-07-02", "b", 0, 50, 999), GOOD[2]]
    assert checks.balance_breaks(df(bad)) == [1, 2]  # the bad row and the next, which now disagrees


def test_row_flags():
    rows = [("2026-07-01", "x" * 200, 5, 5, 0), ("2026-07-02", "Date Transaction Details Debits", 1, 0, 0)]
    f = checks.row_flags(df(rows))
    assert {"debit+credit", "long-narration"} <= set(f[0])
    assert "header-text" in f[1]

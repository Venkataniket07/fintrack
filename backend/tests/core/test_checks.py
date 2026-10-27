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


def paise_df(rows):
    """Frames from the spreadsheet importer: integer paise beside the rupee columns."""
    out = pd.DataFrame(rows, columns=["txn_date", "description", "debit_paise", "credit_paise", "balance_paise"])
    out["debit"], out["credit"], out["balance"] = out.debit_paise / 100, out.credit_paise / 100, out.balance_paise / 100
    return out


DAYS = [("2026-07-01", "a", 1000, 0, 9000), ("2026-07-01", "b", 0, 500, 9500), ("2026-07-01", "c", 200, 0, 9300),
        ("2026-07-02", "d", 300, 0, 9000)]


def test_paise_frames_follow_the_balance_when_days_run_the_other_way():
    days_newest_first = [DAYS[3], DAYS[0], DAYS[1], DAYS[2]]
    assert checks.balance_breaks(paise_df(days_newest_first)) == []


def test_paise_frames_still_name_the_row_that_does_not_follow():
    bad = [DAYS[3], DAYS[0], ("2026-07-01", "b", 0, 500, 9999), DAYS[2]]
    assert checks.balance_breaks(paise_df(bad)) == [2, 3]  # frame index of the altered row and the next one


def test_a_paise_frame_with_a_missing_balance_is_read_without_one():
    rows = [DAYS[0], DAYS[1], ("2026-07-01", "x", 50, 0, None)]
    out = paise_df(rows)
    out["balance_paise"] = out["balance_paise"].astype("Int64")
    assert checks.balance_breaks(out) == []

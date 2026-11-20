import random

import pandas as pd
import pytest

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


# Frames without integer paise (a ruled-table PDF, a bank with no profile) carry rupee floats. The chain is still
# compared to the paisa: a 1-paisa break is as real as any other.
def rupees(*rows: tuple[str, int, int, int]):
    """(date, debit, credit, balance), each amount in paise, as the rupee floats a reader would hand over."""
    return pd.DataFrame([(d, "x", dr / 100, cr / 100, b / 100) for d, dr, cr, b in rows],
                        columns=["txn_date", "description", "debit", "credit", "balance"])


@pytest.mark.parametrize("opening, debit", [(5533012, 497054), (1679240, 191826), (1073060, 477046)])
def test_a_one_paisa_break_is_found_in_rupee_floats(opening: int, debit: int):
    right = opening - debit
    ok = rupees(("2026-07-01", 0, 0, opening), ("2026-07-02", debit, 0, right))
    off = rupees(("2026-07-01", 0, 0, opening), ("2026-07-02", debit, 0, right + 1))
    assert checks.balance_breaks(ok) == []
    assert checks.balance_breaks(off) == [1]


def test_a_correct_chain_of_rupee_floats_is_never_flagged_and_a_one_paisa_break_always_is():
    rnd = random.Random(7)
    for _ in range(2000):
        opening, debit, credit = rnd.randint(100_000, 9_000_000), rnd.randint(100, 500_000), rnd.randint(100, 500_000)
        mid = opening - debit
        end = mid + credit
        rows = [("2026-07-01", 0, 0, opening), ("2026-07-02", debit, 0, mid), ("2026-07-03", 0, credit, end)]
        assert checks.balance_breaks(rupees(*rows)) == []
        off = [rows[0], rows[1], ("2026-07-03", 0, credit, end - 1)]
        assert checks.balance_breaks(rupees(*off)) == [2]


def test_a_one_paisa_break_is_found_in_a_newest_first_file_of_rupee_floats():
    rows = [("2026-07-03", 0, 500, 9500 + 1), ("2026-07-02", 100, 0, 9000), ("2026-07-01", 0, 0, 9100)]
    assert checks.balance_breaks(rupees(*rows)) == [0]


def test_a_row_without_a_balance_does_not_break_the_chain_of_rupee_floats():
    ok = rupees(("2026-07-01", 0, 0, 10000), ("2026-07-02", 100, 0, 9900), ("2026-07-03", 100, 0, 9800))
    ok.loc[1, "balance"] = float("nan")
    assert checks.balance_breaks(ok) == [2]  # a missing balance is not carried forward: the next row meets the last printed one

import pandas as pd

from app import parsers
from app.dedupe import dedupe_key, file_hash

ROW = {"txn_date": "2026-07-01", "description": " UPI-X ", "debit": 10.0, "credit": 0.0, "balance": 90.0}


def test_narration_wording_does_not_matter_when_balance_is_known():
    assert dedupe_key(ROW, "HDFC") == dedupe_key({**ROW, "description": "UPI-X page no 3 header text"}, "HDFC")


def test_narration_is_the_tiebreaker_without_a_balance():
    a = {**ROW, "balance": float("nan")}
    assert dedupe_key(a, "A") == dedupe_key({**a, "description": "upi-x"}, "A")
    assert dedupe_key(a, "A") != dedupe_key({**a, "description": "upi-y"}, "A")


def test_key_differs_by_account_amount_balance_and_occurrence():
    assert dedupe_key(ROW, "HDFC") != dedupe_key(ROW, "Indian Bank")
    assert dedupe_key(ROW, "HDFC") != dedupe_key({**ROW, "debit": 11.0}, "HDFC")
    assert dedupe_key(ROW, "HDFC") != dedupe_key({**ROW, "balance": 80.0}, "HDFC")
    assert dedupe_key(ROW, "HDFC") != dedupe_key({**ROW, "_occ": 1}, "HDFC")  # same-day duplicates


def test_missing_balance_ok():
    assert dedupe_key({**ROW, "balance": float("nan")}, "A") == dedupe_key({**ROW, "balance": pd.NA}, "A")


def test_paise_columns_and_rupee_floats_give_the_same_key():
    """A spreadsheet row (paise) and a PDF row (rupee floats) of one transaction collide."""
    assert dedupe_key({**ROW, "debit_paise": 1000, "credit_paise": 0, "balance_paise": 9000}, "A") == dedupe_key(ROW, "A")
    # 620.5 and 90.1 are not exact in binary; rounding to paise must still agree
    assert dedupe_key({**ROW, "debit": 620.5, "balance": 90.1, "debit_paise": 62050, "balance_paise": 9010}, "A") == \
        dedupe_key({**ROW, "debit": 620.5, "balance": 90.1}, "A")


def test_same_day_identical_narrations_keep_distinct_keys(fx):
    """Two ZOMATO lines on one day differ by running balance, so dropping the narration does not merge them."""
    xl, _ = parsers.parse_file("hdfc_statement.xlsx", fx["hdfc_statement.xlsx"])
    keys = {dedupe_key(r, "HDFC") for r in xl.to_dict("records")}
    assert len(keys) == len(xl)


def test_file_hash():
    assert file_hash(b"a") == file_hash(b"a") != file_hash(b"b")

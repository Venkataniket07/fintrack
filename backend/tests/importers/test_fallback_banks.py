"""The generic reader names a bank exactly as its profile does, so a file read either way finds the same
account. Invented data."""

import pytest

from app import parsers, sheets

HEADER = "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
ROW = "01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"


@pytest.mark.parametrize("profile", sheets.load_profiles(), ids=lambda p: p.name)
def test_every_profile_is_also_found_by_the_fallback_under_its_own_name(profile: sheets.Profile) -> None:
    assert parsers.detect_bank(profile.detect[0]) == profile.name


@pytest.mark.parametrize("text, bank", [
    ("Bank of Baroda", "Bank of Baroda"),
    ("INDIAN BANK Statement of account", "Indian Bank"),
    ("Statement from Union Bank of India", "Union Bank"),
    ("AXIS BANK Statement", "Axis"),
])
def test_a_file_with_an_unknown_layout_is_named_like_the_profile(text: str, bank: str) -> None:
    df, got = parsers.parse_file("statement.csv", f"{text}\n{HEADER}{ROW}".encode())
    assert got == bank and len(df) == 1

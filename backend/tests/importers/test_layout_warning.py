"""A file that no bank profile could read but whose header names a known bank carries a warning. Invented data."""

import pytest

from app import parsers, pdf_layout


def renamed(fx: dict[str, bytes]) -> bytes:
    return fx["hdfc.csv"].replace(b"Withdrawal Amt.", b"Debit Amount")


def test_a_renamed_column_names_the_bank_whose_layout_changed(fx: dict[str, bytes]) -> None:
    df, bank = parsers.parse_file("hdfc.csv", renamed(fx))
    assert bank == "HDFC" and len(df) > 0  # the generic reader still reads the rows
    assert df.attrs["layout_changed"] == "HDFC"


def test_a_file_a_profile_reads_has_no_warning(fx: dict[str, bytes]) -> None:
    df, bank = parsers.parse_file("hdfc.csv", fx["hdfc.csv"])
    assert bank == "HDFC"
    assert df.attrs.get("layout_changed") is None


def test_a_bank_without_a_profile_has_no_warning() -> None:
    data = b"Kotak Mahindra Bank\nDate,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"
    df, bank = parsers.parse_file("kotak.csv", data)
    assert bank == "Kotak" and df.attrs.get("layout_changed") is None


def test_a_header_with_no_bank_name_has_no_warning() -> None:
    data = b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"
    df, bank = parsers.parse_file("x.csv", data)
    assert bank is None and df.attrs.get("layout_changed") is None


def test_a_pdf_the_layout_reader_gives_up_on_carries_the_warning(fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pdf_layout, "read_statement", lambda pages: None)
    df, bank = parsers.parse_file("hdfc.pdf", fx["hdfc.pdf"])
    assert bank == "HDFC" and df.attrs["layout_changed"] == "HDFC"

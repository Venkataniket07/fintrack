"""Characterisation of the generic parsers on synthetic spreadsheets. PDFs are in test_pdf_layout.py."""
import pytest

from app import checks, parsers
from tests.conftest import expected, got


@pytest.mark.parametrize("name", ["hdfc.xlsx", "hdfc_desc.xlsx", "hdfc.csv"])
def test_hdfc_spreadsheet(fx, hdfc_rows, name):
    df, bank = parsers.parse_file(name, fx[name])
    assert bank == "HDFC"
    assert sorted(got(df)) == sorted(expected(hdfc_rows))
    assert checks.balance_breaks(df) == []


def test_hdfc_same_day_duplicates_kept(fx):
    df, _ = parsers.parse_file("hdfc.xlsx", fx["hdfc.xlsx"])
    zomato = df[df.description.str.contains("ZOMATO")]
    assert len(zomato) == 2 and zomato.txn_date.nunique() == 1


def test_unsupported_type():
    with pytest.raises(ValueError):
        parsers.parse_file("notes.txt", b"x")

"""Counting a PDF's pages and reporting progress while it is read. Invented PDFs."""

from pathlib import Path

import pandas as pd
import pytest
from pdfplumber.utils.exceptions import PdfminerException

from app import config, parsers
from tests.fixtures.make import PW


def test_the_page_count_is_found_without_reading_the_pages(fx: dict[str, bytes]) -> None:
    n = parsers.pdf_page_count(fx["hdfc.pdf"])
    assert n >= 1
    df, _ = parsers.parse_file("s.pdf", fx["hdfc.pdf"])
    assert len(df) > 0


def test_a_locked_pdf_needs_its_password_to_be_counted(fx: dict[str, bytes]) -> None:
    for wrong in (None, "not-the-password"):
        with pytest.raises(parsers.PasswordRequired):
            parsers.pdf_page_count(fx["hdfc_locked.pdf"], wrong)
    assert parsers.pdf_page_count(fx["hdfc_locked.pdf"], PW) >= 1


def test_progress_is_reported_once_per_page_in_order(fx: dict[str, bytes]) -> None:
    total = parsers.pdf_page_count(fx["hdfc.pdf"])
    seen: list[tuple[int, int]] = []
    parsers.parse_file("s.pdf", fx["hdfc.pdf"], None, None, lambda done, of: seen.append((done, of)))
    assert seen == [(n, total) for n in range(1, total + 1)]


def test_the_rows_are_the_same_with_and_without_a_progress_callback(fx: dict[str, bytes]) -> None:
    plain, bank = parsers.parse_file("s.pdf", fx["hdfc.pdf"])
    watched, bank_too = parsers.parse_file("s.pdf", fx["hdfc.pdf"], None, None, lambda *_: None)
    assert bank == bank_too and plain.equals(watched)


def test_too_many_pages_is_still_refused_before_any_page_is_read(fx: dict[str, bytes]) -> None:
    seen: list[tuple[int, int]] = []
    with pytest.raises(parsers.TooManyPages):
        parsers.parse_file("s.pdf", fx["hdfc.pdf"], None, 0, lambda done, of: seen.append((done, of)))
    assert seen == []


@pytest.mark.parametrize("primary_error", [True, False])
def test_liteparse_recovers_transactions_when_the_primary_reader_fails(
    fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, primary_error: bool,
) -> None:
    source = fx["hdfc.pdf"]
    expected, expected_bank = parsers.parse_file("statement.pdf", source)

    def unreadable(*args: object):
        if primary_error:
            raise PdfminerException("could not extract words")
        return pd.DataFrame(columns=parsers.COLS), None

    monkeypatch.setattr(parsers, "_read_pdf", unreadable)
    monkeypatch.setattr(config, "PDF_OCR_BACKEND", "tesseract")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    recovered, bank = parsers.parse_file("statement.pdf", source)
    money = ["txn_date", "debit_paise", "credit_paise", "balance_paise"]
    assert bank == expected_bank
    assert recovered[money].equals(expected[money])

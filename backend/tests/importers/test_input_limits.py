"""Files built to cost far more than they hold: a lone far cell, blank lines without end, an inflating zip or
PDF stream. Each is refused before the work, with a typed error. Invented data."""

import io
import zlib

import openpyxl
import pytest

from app import config, parsers, sheets
from tests.fixtures.make import PW


def xlsx(cells: dict[str, str | int]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    for ref, value in cells.items():
        ws[ref] = value
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_a_lone_far_cell_is_refused_not_padded_into_a_grid() -> None:
    data = xlsx({"A1": "Date", "XFD1048576": "x"})
    with pytest.raises(sheets.SheetTooLarge):
        parsers.parse_file("s.xlsx", data)


def test_a_sheet_with_few_cells_is_read_as_before() -> None:
    sheets.read_grids(xlsx({"A1": "Date", "B2": 5}))


def test_a_csv_with_endless_blank_lines_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_GRID_ROWS", 100)
    data = b"Date,Narration,Debit,Credit,Balance\n" + b"\n" * 500
    with pytest.raises(sheets.SheetTooLarge):
        parsers.parse_file("s.csv", data)
    with pytest.raises(sheets.SheetTooLarge):
        sheets.read_grids(data)


def test_a_csv_with_a_million_columns_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_GRID_COLUMNS", 50)
    data = b"," * 5000 + b"\n"
    with pytest.raises(sheets.SheetTooLarge):
        parsers.parse_file("s.csv", data)


def test_a_zip_that_inflates_past_the_limit_is_refused_before_it_is_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    data = xlsx({"A1": "Date", "A2": "x" * 4000})
    monkeypatch.setattr(config, "MAX_INFLATED_BYTES", 2000)
    with pytest.raises(sheets.SheetTooLarge, match="inflate"):
        parsers.parse_file("s.xlsx", data)
    with pytest.raises(sheets.SheetTooLarge):
        sheets.read_grids(data)


def test_an_xls_with_too_many_cells_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    import xlrd

    class Sheet:
        nrows, ncols = 65_536, 256

    class Book:
        datemode = 0

        def sheets(self) -> list[Sheet]:
            return [Sheet()]

    monkeypatch.setattr(xlrd, "open_workbook", lambda **_: Book())
    with pytest.raises(sheets.SheetTooLarge):
        sheets.read_grids(b"\xd0\xcf\x11\xe0" + b"\x00" * 600)


def test_a_pdf_stream_that_inflates_past_the_limit_is_refused(fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    parsers.parse_file("s.pdf", fx["hdfc.pdf"])  # fine at the real limit
    monkeypatch.setattr(config, "MAX_STREAM_BYTES", 300)
    with pytest.raises(parsers.StreamTooLarge):
        parsers.parse_file("s.pdf", fx["hdfc.pdf"])


def test_the_stream_limit_leaves_ordinary_inflation_alone() -> None:
    import importlib

    parsers.limit_pdf_streams()
    capped = getattr(importlib.import_module("pdfminer.pdftypes"), "zlib")
    assert capped.decompress(zlib.compress(b"x" * 10_000)) == b"x" * 10_000
    with pytest.raises(zlib.error):
        capped.decompress(b"not zlib")
    with pytest.raises(zlib.error):
        capped.decompress(zlib.compress(b"x" * 10_000)[:-6])  # truncated


def test_a_locked_pdf_still_asks_for_its_password(fx: dict[str, bytes]) -> None:
    with pytest.raises(parsers.PasswordRequired):
        parsers.parse_file("s.pdf", fx["hdfc_locked.pdf"])
    df, _ = parsers.parse_file("s.pdf", fx["hdfc_locked.pdf"], PW)
    assert len(df) > 0

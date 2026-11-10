"""Statement header: holder, masked account number, period, SBI MOD balance. Invented data throughout."""
import io

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from app import parsers, sheets
from app.header import Header, HeaderSpec, parse_spec, read_header
from app.pdf_layout import Line, Word, _header_rows

HDFC = Header("TEST USER ONE", "XXXXXXXXXX0001", "2026-07-01", "2026-09-30")
INDIAN_XLSX = Header("Test User One")  # the export masks the whole number and prints no period
INDIAN_PDF = Header("Test User One", "XXXXXX0001")
UNION = Header("TEST USER ONE", "XXXXXX0001", "2026-04-03", "2026-05-12")
BOB = Header("TEST USER ONE", "XXXXXX0001", "2026-04-01", "2026-05-07")
AXIS = Header("TEST USER ONE", "XXXXXXXX0001", "2026-04-01", "2026-05-31")
SBI = Header("Test User One", "XXXXXXX0001", "2026-07-01", "2026-09-30", 32_000_000, "2026-10-21")


def header(fx, name: str) -> Header:
    h = parsers.parse_file(name, fx[name])[0].attrs["header"]
    assert isinstance(h, Header)
    return h


def sheet(wb: Workbook) -> Worksheet:
    ws = wb.active
    assert isinstance(ws, Worksheet)
    return ws


def edited(fx, name: str, **cells: str) -> Header:
    """The header after changing cells (keyword = cell address, e.g. E15) of the spreadsheet `name`."""
    wb = load_workbook(io.BytesIO(fx[name]))
    for addr, value in cells.items():
        sheet(wb)[addr] = value
    buf = io.BytesIO()
    wb.save(buf)
    st = sheets.read_statement(buf.getvalue())
    assert st is not None
    return st.header


@pytest.mark.parametrize("name,want", [
    ("hdfc_statement.xlsx", HDFC),
    ("hdfc.pdf", HDFC),
    ("indian_bank_statement.xlsx", INDIAN_XLSX),
    ("indian_bank.pdf", INDIAN_PDF),
    ("sbi_statement.xlsx", SBI),
    ("sbi.pdf", SBI),
    ("union_bank.pdf", UNION),
    ("bob.pdf", BOB),
    ("axis.pdf", AXIS),
    ("axis_statement.xlsx", AXIS),
])
def test_every_field_per_bank_and_format(fx, name, want):
    assert header(fx, name) == want


def test_the_full_account_number_is_never_kept(fx):
    h = header(fx, "hdfc.pdf")
    assert "50100000000001" not in repr(h)
    assert h.account_no_masked is not None and h.account_no_masked.count("X") == 10


# A field that is not there is None, never a guess.
def test_a_number_masked_to_the_end_is_not_a_number(fx):
    assert edited(fx, "hdfc_statement.xlsx", E15="Account No :xxxxxxxxxxxxxx SAVINGS").account_no_masked is None


def test_fewer_than_four_digits_is_not_enough_to_identify_an_account(fx):
    assert edited(fx, "sbi_statement.xlsx", B9="Account Number : XXXXXXXX001").account_no_masked is None
    assert edited(fx, "sbi_statement.xlsx", B9="Account Number : XXXXXXX0001").account_no_masked == "XXXXXXX0001"


def test_a_line_without_a_title_is_not_a_holder(fx):
    assert edited(fx, "hdfc_statement.xlsx", A6="TEST USER ONE").holder_name is None


def test_a_holder_with_digits_or_an_address_is_refused(fx):
    assert edited(fx, "hdfc_statement.xlsx", A6="DR NO 5 TEST ROAD").holder_name is None
    assert edited(fx, "hdfc_statement.xlsx", A6="MR test@example.invalid").holder_name is None


def test_only_the_header_block_is_searched_not_the_rows(fx):
    wb = load_workbook(io.BytesIO(fx["hdfc_statement.xlsx"]))
    sheet(wb)["A6"] = None
    sheet(wb)["B23"] = "MR SOMEONE ELSE"  # a narration in the first data row
    buf = io.BytesIO()
    wb.save(buf)
    st = sheets.read_statement(buf.getvalue())
    assert st is not None and st.header.holder_name is None


def test_a_period_in_the_wrong_order_or_not_a_date_is_none(fx):
    for text in ("Statement From : 30/09/2026 To : 01/07/2026", "Statement From : 31/02/2026 To : 30/09/2026"):
        h = edited(fx, "hdfc_statement.xlsx", A16=text)
        assert (h.period_from, h.period_to) == (None, None)


def test_the_mod_balance_needs_its_date_and_a_credit_suffix(fx):
    no_date = edited(fx, "sbi_statement.xlsx", A4="Date of Statement : not a date")
    assert (no_date.mod_balance_paise, no_date.mod_balance_date) == (None, None)
    debit = edited(fx, "sbi_statement.xlsx", A7="MOD Bal   :  3,20,000.00DR")
    assert (debit.mod_balance_paise, debit.mod_balance_date) == (None, None)
    no_mod = edited(fx, "sbi_statement.xlsx", A7="Something else")
    assert no_mod.mod_balance_paise is None and no_mod.holder_name == "Test User One"


def test_a_bank_with_no_header_rules_reads_nothing():
    assert read_header([["MR TEST USER ONE", "Account No : 50100000000001"]], HeaderSpec()) == Header()


def test_every_bank_profile_has_header_rules():
    for p in sheets.load_profiles():
        assert p.header.holder and p.header.account_no, p.name


def test_a_bad_header_block_fails_when_profiles_load():
    with pytest.raises(ValueError, match="unknown header keys"):
        parse_spec({"nickname": ["x"]}, "t.yaml")
    with pytest.raises(ValueError, match="list of strings"):
        parse_spec({"holder": "x"}, "t.yaml")
    with pytest.raises(ValueError):
        parse_spec({"holder": ["("]}, "t.yaml")  # not a regex
    with pytest.raises(ValueError, match="capture group"):
        parse_spec({"holder": ["Mr .+"]}, "t.yaml")
    with pytest.raises(ValueError, match="capture group"):
        parse_spec({"period": ["From (.+)"]}, "t.yaml")  # a period needs two


def line(top: float, *pieces: tuple[str, float, float]) -> Line:
    return Line(0, top, [Word(t, x0, x1, top, 8) for t, x0, x1 in pieces])


LABEL = ("Account Holder Name", 30, 120)
VALUE = ("Test User", 200, 250)


def test_a_wrapped_value_is_joined_even_with_the_other_column_between():
    rows = _header_rows([
        line(100, LABEL, VALUE),
        line(107, ("Opening Balance INR 5,000.00", 300, 420)),
        line(111, ("One", 225, 250)),  # right-aligned with the value
    ])
    assert rows == [["Account Holder Name", "Test User One"], ["Opening Balance INR 5,000.00"]]


def test_a_lone_line_is_not_joined_when_far_off_unaligned_or_not_words():
    for extra in (line(140, ("One", 225, 250)),          # too far below
                  line(110, ("One", 100, 130)),           # not lined up with the value
                  line(110, ("One 1", 225, 250))):        # not plain words
        rows = _header_rows([line(100, LABEL, VALUE), extra])
        assert rows[0] == ["Account Holder Name", "Test User"]
        assert len(rows) == 2


def test_a_value_under_its_label_is_paired_only_when_the_profile_asks_for_it():
    lines = [line(100, ("Account Number", 60, 110)), line(114, ("1000000001", 26, 80)), line(128, ("Branch", 300, 330))]
    assert _header_rows(lines) == [["Account Number"], ["1000000001"], ["Branch"]]
    assert _header_rows(lines, stacked=True)[-1] == ["Account Number 1000000001"]  # overlapping columns only
    assert ["Branch 1000000001"] not in _header_rows(lines, stacked=True)

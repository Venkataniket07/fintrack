"""Bank-profile spreadsheet importer, on synthetic statements laid out like the real exports."""
import io

import pytest
from openpyxl import load_workbook

from app import checks, parsers, sheets
from tests.conftest import expected, got


def statement(data: bytes) -> sheets.Statement:
    st = sheets.read_statement(data)
    assert st is not None
    return st


LAYOUTS = [
    ("hdfc_statement.xlsx", "HDFC", "hdfc_rows"),
    ("hdfc_statement_desc.xlsx", "HDFC", "hdfc_rows"),
    ("indian_bank_statement.xlsx", "Indian Bank", "indian_rows"),
    ("sbi_statement.xlsx", "SBI", "sbi_rows"),
]


def edit(data, fn):
    wb = load_workbook(io.BytesIO(data))
    fn(wb.active)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def find(ws, text, col=1):
    """First row whose cell in `col` is exactly `text`."""
    return next(r for r in range(1, ws.max_row + 1) if str(ws.cell(r, col).value or "").strip() == text)


@pytest.mark.parametrize("name,bank,rows", LAYOUTS)
def test_rows_bank_and_chain(fx, request, name, bank, rows):
    df, detected = parsers.parse_file(name, fx[name])
    assert detected == bank
    assert sorted(got(df)) == sorted(expected(request.getfixturevalue(rows)))
    assert checks.balance_breaks(df) == []


@pytest.mark.parametrize("name,bank,rows", LAYOUTS)
def test_money_is_exact_paise(fx, request, name, bank, rows):
    df, detected = parsers.parse_file(name, fx[name])
    assert detected == bank
    src = request.getfixturevalue(rows)
    assert df.debit_paise.sum() == sum(r.dr for r in src)
    assert df.credit_paise.sum() == sum(r.cr for r in src)
    assert sorted(df.balance_paise) == sorted(r.bal for r in src)


@pytest.mark.parametrize("name,keys", [
    ("hdfc_statement.xlsx", {"debits", "credits", "dr count", "cr count", "closing"}),
    ("hdfc_statement_desc.xlsx", {"debits", "credits", "dr count", "cr count", "closing"}),
    ("indian_bank_statement.xlsx", {"debits", "credits"}),
    ("sbi_statement.xlsx", {"debits", "credits", "dr count", "cr count", "closing"}),
])
def test_footer_totals_reconcile(fx, name, keys):
    st = statement(fx[name])
    assert st.ok
    assert {c["name"].removeprefix("footer ") for c in st.checks if c["name"] != "balance chain"} == keys


def test_sbi_wrapped_halves_are_rejoined(fx, sbi_rows):
    st = statement(fx["sbi_statement.xlsx"])
    assert [r["description"] for r in st.rows] == [" ".join(r.narr.split()) for r in sbi_rows]


def test_sbi_sweep_is_a_plain_debit_row(fx):
    df, _ = parsers.parse_file("sbi_statement.xlsx", fx["sbi_statement.xlsx"])
    sweep = df[df.description.str.startswith("SWEEP TFR DR")]
    assert len(sweep) == 1 and sweep.debit_paise.iloc[0] == 15_500_000 and sweep.credit_paise.iloc[0] == 0


def test_reference_comes_from_the_column_or_the_narration(fx):
    sbi = {r["description"][:12]: r["ref_no"] for r in statement(fx["sbi_statement.xlsx"]).rows}
    assert sbi["DEP TFR IMPS"] == "412300000001"
    assert sbi["DEP TFR UPI/"] == "412400000002"
    assert sbi["DEP TFR NEFT"] == "TESTN00000000001"
    assert sbi["INTEREST CRE"] is None
    ind = statement(fx["indian_bank_statement.xlsx"]).rows
    assert ind[0]["ref_no"] == "426100000001"
    hd = statement(fx["hdfc_statement.xlsx"]).rows
    assert hd[0]["ref_no"] == "0000428157026989"


def test_missing_reference_is_none_not_nan(fx):
    df, _ = parsers.parse_file("sbi_statement.xlsx", fx["sbi_statement.xlsx"])
    missing = df[df.description.str.startswith("INTEREST")]
    assert missing.ref_no.iloc[0] is None


def test_pdf_leak_flags_do_not_fire_on_spreadsheet_narrations(fx):
    """The Indian Bank narration 'Txn Amt. ... Charges' is real text in a cell, not page-header leakage."""
    df, _ = parsers.parse_file("indian_bank_statement.xlsx", fx["indian_bank_statement.xlsx"])
    assert df.description.str.contains("Txn Amt").any()
    assert all(f == [] for f in checks.row_flags(df).values())


def test_all_zero_reference_is_not_a_reference():
    assert sheets.pick_ref("0000000000000000", "NEFT IMPS/412300000001/X", [r"IMPS/(\d{12})"]) == "412300000001"
    assert sheets.pick_ref("0000000000000000", "no ref here", [r"IMPS/(\d{12})"]) is None


def test_narration_continued_on_the_next_row_is_appended(fx, hdfc_rows):
    def split_first(ws):
        ws.insert_rows(24)
        ws.cell(24, 2, "SECOND LINE")

    st = statement(edit(fx["hdfc_statement.xlsx"], split_first))
    assert len(st.rows) == len(hdfc_rows)
    assert st.rows[0]["description"].endswith("ORDER SECOND LINE") and st.ok


def test_edited_footer_total_is_caught(fx):
    def bump(ws):
        r = find(ws, "Total")
        ws.cell(r, 4, ws.cell(r, 4).value + 1)

    st = statement(edit(fx["indian_bank_statement.xlsx"], bump))
    assert not st.ok
    assert [c["name"] for c in st.checks if not c["ok"]] == ["footer debits"]


def test_edited_balance_breaks_the_chain_and_names_the_row(fx):
    def corrupt(ws):
        ws.cell(find(ws, "Date", col=1) + 3, 6, "99999.99")

    st = statement(edit(fx["sbi_statement.xlsx"], corrupt))
    chain = next(c for c in st.checks if c["name"] == "balance chain")
    assert not chain["ok"] and chain["rows"]


def test_sub_paise_amount_is_an_issue_not_a_rounding(fx):
    def bad(ws):
        ws.cell(find(ws, "Date", col=1) + 1, 5, "12.345")

    st = statement(edit(fx["sbi_statement.xlsx"], bad))
    assert any("two decimals" in i for i in st.issues) and not st.ok


def test_file_type_comes_from_content_not_extension(fx, hdfc_rows):
    df, bank = parsers.parse_file("statement.xls", fx["hdfc_statement.xlsx"])
    assert bank == "HDFC" and len(df) == len(hdfc_rows)


def test_encrypted_workbook_is_named_as_such():
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 512 + "EncryptedPackage".encode("utf-16le")
    with pytest.raises(sheets.EncryptedWorkbook):
        sheets.read_grids(ole)


def test_unknown_bank_falls_back_to_generic_detection(fx, hdfc_rows):
    def rebrand(ws):
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and "HDFC" in c.value:
                    c.value = c.value.replace("HDFC", "ACME")

    data = edit(fx["hdfc_statement.xlsx"], rebrand)
    assert sheets.read_statement(data) is None
    df, bank = parsers.parse_file("x.xlsx", data)
    assert bank is None and len(df) == len(hdfc_rows)

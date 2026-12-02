"""PDF statements read by column position, on invented layouts.

The three layouts differ the way the real ones do: HDFC amounts are right-aligned and its narrations
wrap mid-word (also across a page break), Indian Bank amounts are left-aligned behind `INR`, and SBI
amounts are centred with no header text over the columns.
"""
import re

import pandas as pd
import pytest

from app import checks, parsers, pdf_layout
from tests.conftest import expected, got
from tests.fixtures import statements as s
from tests.fixtures.make import PW


def squash(text: str) -> str:
    """Hard-wrapped narrations lose the space at a wrap point, so compare without whitespace."""
    return re.sub(r"\s+", "", text)


def parse(fx: dict[str, bytes], name: str, password: str | None = None) -> tuple[pd.DataFrame, str | None]:
    return parsers.parse_file(name, fx[name], password)


def failed_checks(df: pd.DataFrame) -> list[str]:
    return [c["name"] for c in df.attrs["checks"] if not c["ok"]]


def test_hdfc_pdf_rows_exact_in_paise(fx, hdfc_rows):
    df, bank = parse(fx, "hdfc.pdf")
    assert bank == "HDFC"
    assert got(df) == expected(hdfc_rows)
    assert df.debit_paise.tolist() == [r.dr for r in hdfc_rows]
    assert df.credit_paise.tolist() == [r.cr for r in hdfc_rows]
    assert df.balance_paise.tolist() == [r.bal for r in hdfc_rows]
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []
    assert df.attrs["issues"] == []


def test_hdfc_pdf_keeps_same_day_duplicates(fx):
    df, _ = parse(fx, "hdfc.pdf")
    zomato = df[df.description.str.contains("ZOMATO")]
    assert len(zomato) == 2 and zomato.txn_date.nunique() == 1


def test_hdfc_pdf_page_header_and_footer_stay_out_of_narrations(fx, hdfc_rows):
    """Header block, footer notes and the summary never reach a narration."""
    df, _ = parse(fx, "hdfc.pdf")
    for junk in ("Page No", "Registered Office", "earmarked", "HDFC BANK LIMITED", "STATEMENT SUMMARY", "Cust ID"):
        assert not df.description.str.contains(junk, case=False).any(), junk
    assert [squash(d) for d in df.description] == [squash(r.narr) for r in hdfc_rows]


def test_hdfc_pdf_wrapped_narration_joined_without_separator(fx, hdfc_rows):
    """A VPA split across lines, and a narration continued on the next page, come back whole."""
    df, _ = parse(fx, "hdfc.pdf")
    vpa = df[df.description.str.contains("SWIGGY@YBL")]
    assert len(vpa) == 1
    last_of_page = hdfc_rows[8]  # row 9 closes page 1 and continues on page 2
    assert squash(df.description[8]) == squash(last_of_page.narr)
    assert len(df.description[8]) >= len(last_of_page.narr) - 1  # at most the space at the wrap point is lost


def test_hdfc_pdf_reference_read_by_position(fx, hdfc_rows):
    """The 16-digit reference sits in its own column, not inside the narration or the dates."""
    df, _ = parse(fx, "hdfc.pdf")
    assert df.ref_no.tolist() == [r.ref for r in hdfc_rows]


def test_locked_hdfc_pdf_reads_like_the_plain_one(fx, hdfc_rows):
    df, bank = parse(fx, "hdfc_locked.pdf", PW)
    assert bank == "HDFC"
    assert got(df) == expected(hdfc_rows)


def test_indian_pdf_rows_exact_in_paise(fx, indian_rows):
    df, bank = parse(fx, "indian_bank.pdf")
    assert bank == "Indian Bank"  # counterparty IFSCs in narrations do not decide the bank
    assert got(df) == expected(indian_rows)
    assert df.debit_paise.tolist() == [r.dr for r in indian_rows]
    assert df.credit_paise.tolist() == [r.cr for r in indian_rows]
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []


def test_indian_pdf_amount_inside_narration_is_not_a_column(fx):
    """'Txn Amt. 1,00,000.00 Charges' must not become a credit next to the debit."""
    df, _ = parse(fx, "indian_bank.pdf")
    row = df[df.description.str.contains("Txn Amt")].iloc[0]
    assert (row.debit_paise, row.credit_paise) == (10_000_000, 0)
    assert "1,00,000.00" in row.description
    assert (df.debit_paise.gt(0) & df.credit_paise.gt(0)).sum() == 0


def test_indian_pdf_narrations_carry_no_column_text(fx, indian_rows):
    """No `INR` or `-` from the amount columns, and no page header text."""
    df, _ = parse(fx, "indian_bank.pdf")
    assert not df.description.str.contains(r"\bINR\b").any()
    assert not df.description.str.contains(r"Transaction Details|Page \d", case=False).any()
    assert [squash(d) for d in df.description] == [squash(r.narr) for r in indian_rows]


def test_indian_pdf_reference_from_description(fx):
    """No reference column: the UPI reference inside the description is used, as for the spreadsheet."""
    df, _ = parse(fx, "indian_bank.pdf")
    assert df.ref_no.tolist()[:2] == ["426100000001", "426100000002"]
    assert df.ref_no.isna().sum() == 5  # cash deposit, NEFT, NACH, interest and ATM carry none


def test_sbi_pdf_rows_exact_in_paise(fx, sbi_rows):
    df, bank = parse(fx, "sbi.pdf")
    assert bank == "SBI"
    assert got(df) == expected(sbi_rows)
    assert df.debit_paise.tolist() == [r.dr for r in sbi_rows]
    assert df.credit_paise.tolist() == [r.cr for r in sbi_rows]
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []


def test_sbi_pdf_first_row_side_comes_from_its_column(fx, sbi_rows):
    """The first row is a credit, and nothing before it says so but its position."""
    df, _ = parse(fx, "sbi.pdf")
    assert (df.debit_paise[0], df.credit_paise[0]) == (0, sbi_rows[0].cr)


def test_sbi_pdf_narration_starts_with_the_line_above_the_date(fx, sbi_rows):
    """The transaction type is printed above the date line and the rest below; they are one narration."""
    df, _ = parse(fx, "sbi.pdf")
    assert [squash(d) for d in df.description] == [squash(r.narr) for r in sbi_rows]
    assert df.description[0].startswith("DEP TFR IMPS/")
    assert df.description[3].startswith("CSH DEP (CDM) CDM")
    assert df.description[8] == "INTEREST CREDIT"


def test_union_pdf_rows_exact_in_paise(fx, union_rows):
    df, bank = parse(fx, "union_bank.pdf")
    assert bank == "Union Bank"
    assert got(df) == expected(union_rows)
    assert df.debit_paise.tolist() == [r.dr for r in union_rows]
    assert df.credit_paise.tolist() == [r.cr for r in union_rows]
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []


def test_union_pdf_side_comes_from_the_suffix_not_a_guess(fx):
    """No opening balance is printed: the first row's side is its suffix, and nothing is guessed."""
    df, _ = parse(fx, "union_bank.pdf")
    assert df.attrs["issues"] == []
    assert (df.debit_paise[0], df.credit_paise[0]) == (45_000, 0)


def test_union_pdf_tran_id_is_the_reference_and_not_the_narration(fx, union_rows):
    df, _ = parse(fx, "union_bank.pdf")
    assert df.ref_no.tolist() == [r.ref for r in union_rows]
    assert [squash(d) for d in df.description] == [squash(r.narr) for r in union_rows]


def test_union_pdf_column_titles_and_page_furniture_stay_out_of_narrations(fx):
    df, _ = parse(fx, "union_bank.pdf")
    assert not df.description.str.contains(r"Tran Id|Remarks|Amount|Page \d", case=False).any()


def test_a_suffix_that_contradicts_the_balance_fails_the_continuity_check():
    """The suffix is read, not trusted: the balance chain still decides."""
    page = [word("Date", 34, 90), word("Remarks", 140, 90)]
    for k, (side, bal) in enumerate([("Cr", "1,500.00"), ("Cr", "1,000.00")]):
        top = 100.0 + 20 * k
        # two days: on one date the balance may legitimately reorder the rows (app/chain.py)
        page += [word(f"0{k + 1}-07-2026", 34, top), word(f"S1000000{k}", 90, top), word("UPI/X", 140, top)]
        page += [right_aligned(f"500.00({side})", 470, top), right_aligned(f"{bal}(Cr)", 560, top)]
    st = pdf_layout.read_statement([page])
    assert st is not None
    assert [r["credit_paise"] for r in st.rows] == [50_000, 50_000]
    assert not st.ok


def test_bob_pdf_rows_exact_in_paise(fx, bob_rows):
    df, bank = parse(fx, "bob.pdf")
    assert bank == "Bank of Baroda"
    assert got(df) == expected(bob_rows)
    assert df.debit_paise.tolist() == [r.dr for r in bob_rows]
    assert df.credit_paise.tolist() == [r.cr for r in bob_rows]
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []
    assert df.attrs["issues"] == []


def test_bob_pdf_opening_balance_line_is_the_opening_not_a_row(fx):
    df, _ = parse(fx, "bob.pdf")
    assert df.attrs["opening_paise"] == s.BOB_OPENING
    assert not df.description.str.contains("Opening", case=False).any()


def test_bob_pdf_description_lines_above_and_below_go_to_their_own_row(fx, bob_rows):
    """The description is centred on the figures: the line above and the tail below belong to one row, never the next."""
    df, _ = parse(fx, "bob.pdf")
    assert [squash(d) for d in df.description] == [squash(r.narr) for r in bob_rows]


def test_bob_pdf_serial_numbers_and_page_furniture_stay_out_of_narrations(fx):
    df, _ = parse(fx, "bob.pdf")
    assert not df.description.str.contains(r"Sr\.No|Transaction Date|Value Date|Cheque|Page \d|10:30:00", case=False).any()
    assert not df.description.str.match(r"^\d+\s").any()


def test_bob_pdf_reference_from_description(fx):
    df, _ = parse(fx, "bob.pdf")
    assert df.ref_no.tolist()[1:3] == ["426300000001", "426300000002"]


def test_a_line_before_the_first_amount_is_not_a_serial_number_row():
    """A number then a date starts a row; a bare number line does not."""
    page = [word("42", 33, 90), word("Description", 137, 90)]
    st = pdf_layout.read_statement([page])
    assert st is None


@pytest.mark.parametrize("side", ["debit", "credit"])
def test_one_sided_statement_uses_balance_movement(side):
    rows = s.hdfc_rows()
    items = [(r.d, r.narr, r.dr, 0, r.ref) if side == "debit" else (r.d, r.narr, 0, r.cr, r.ref)
             for r in rows if (r.dr if side == "debit" else r.cr)]
    one = s._build(s.HDFC_OPENING, items)
    df, _ = parsers.parse_file("hdfc.pdf", s.hdfc_pdf(one))
    assert got(df) == expected(one)
    assert checks.balance_breaks(df) == []
    assert failed_checks(df) == []


def word(text: str, x0: float, top: float, size: float = 8.0) -> pdf_layout.Word:
    return pdf_layout.Word(text, x0, x0 + 4.4 * len(text), top, size)


def right_aligned(text: str, x1: float, top: float) -> pdf_layout.Word:
    return word(text, x1 - 4.4 * len(text), top)


def test_reference_touching_a_long_narration_is_split_off_by_position():
    """A narration that runs up to the reference column shares a segment with it; the column decides."""
    page = []
    for k, (ref_x, side) in enumerate([(289, "dr"), (289, "cr"), (287, "dr")]):
        top = 100.0 + 20 * k
        page += [word("01/07/26", 34, top), word("X" * 45, 68, top), word("0000428157026989", ref_x, top)]
        page += [right_aligned("500.00", 470 if side == "dr" else 548, top), right_aligned("1,000.00", 627, top)]
    st = pdf_layout.read_statement([page])
    assert st is not None
    third = st.rows[2]
    assert third["description"] == "X" * 45
    assert third["ref_no"] == "0000428157026989"
    assert (third["debit_paise"], third["credit_paise"]) == (50_000, 0)


def test_label_above_the_first_row_of_a_page_is_not_page_furniture():
    """The same transaction label starts both pages; it belongs to its row, whatever its text repeats."""
    pages = []
    for _ in range(2):
        page = [word("Balance", 500, 20)]  # a column title repeated per page: furniture
        for k in range(2):
            top = 100.0 + 40 * k
            page += [word("DEP TFR", 138, top - 6), word("01/07/2026", 27, top), word("IMPS/42", 138, top)]
            page += [word("-", 352, top), right_aligned("500.00", 412, top), word("-", 482, top), right_aligned("1,000.00", 554, top)]
        pages.append(page)
    st = pdf_layout.read_statement(pages)
    assert st is not None
    assert [r["description"] for r in st.rows] == ["DEP TFR IMPS/42"] * 4


def union_page(rows: list[tuple[str, str, str, float, str]], split_dates: bool) -> list[pdf_layout.Word]:
    """Union Bank lines of (date, narration, amount, amount x1, balance). The sides print at different x positions."""
    page = [word("Union", 30, 20), word("Bank", 60, 20)]
    for k, (date, narration, amount, x1, balance) in enumerate(rows):
        top = 100.0 + 26 * k
        figures = [word(f"S{k}0000{k}", 84, top + 6), right_aligned(amount, x1, top + 6), right_aligned(balance, 560, top + 6)]
        if split_dates:
            day, year = date.rsplit("-", 1)
            page += [word(day + "-", 35, top), word(narration, 158, top), word(year, 38, top + 12), word("/tail", 158, top + 12)] + figures
        else:
            page += [word(date, 35, top + 6), word(narration, 158, top + 6)] + figures
    return page


UNION_ROWS = [("03-01-2023", "UPI/1", "500.00(Dr)", 410.0, "503.30(Cr)"),
              ("04-01-2023", "UPI/2", "500.00(Cr)", 486.0, "1003.30(Cr)"),
              ("05-01-2023", "UPI/3", "37.00(Dr)", 410.0, "966.30(Cr)")]


def test_union_amount_suffix_names_the_side_when_the_sides_print_apart():
    st = pdf_layout.read_statement([union_page(UNION_ROWS, split_dates=False)])
    assert st is not None
    assert st.issues == []
    assert [(r["debit_paise"], r["credit_paise"]) for r in st.rows] == [(50_000, 0), (0, 50_000), (3_700, 0)]


def test_union_date_wrapped_over_two_lines_is_read_as_one_row():
    st = pdf_layout.read_statement([union_page(UNION_ROWS, split_dates=True)])
    assert st is not None
    assert st.issues == []
    assert [r["txn_date"] for r in st.rows] == ["2023-01-03", "2023-01-04", "2023-01-05"]
    assert [r["description"] for r in st.rows] == ["UPI/1 /tail", "UPI/2 /tail", "UPI/3 /tail"]
    assert [r["balance_paise"] for r in st.rows] == [50_330, 100_330, 96_630]


@pytest.mark.parametrize("pw", [None, "wrong"])
def test_locked_pdf_missing_or_wrong_password(fx, pw):
    """pdfplumber wraps the password error; the caller still gets PasswordRequired."""
    with pytest.raises(parsers.PasswordRequired):
        parse(fx, "hdfc_locked.pdf", pw)


def test_pdf_without_statement_rows_is_empty_not_an_error():
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    import io

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(50, 800, "A letter about something else, 12 July 2026, no table in it")
    c.save()
    df, _ = parsers.parse_file("letter.pdf", buf.getvalue())
    assert df.empty


def test_closing_balance_line_is_not_a_transaction_without_an_amount():
    """A dated 'Closing Balance' line carries only a balance, like the opening line: neither is an issue."""
    def line(top, date, label, *figures):
        words = [pdf_layout.Word(date, 20, 70, top, 8), pdf_layout.Word(label, 90, 150, top, 8)]
        words += [pdf_layout.Word(text, x1 - 8 * len(text) / 2, x1, top, 8) for text, x1 in figures]
        return words

    bal = 470
    page = (line(10, "01-11-2026", "Opening Balance", ("1,000.00", bal))
            + line(30, "02-11-2026", "Salary", ("5,000.00", 400), ("6,000.00", bal))
            + line(50, "03-11-2026", "Rent", ("2,000.00", 330), ("4,000.00", bal))
            + line(70, "30-11-2026", "Closing Balance", ("4,000.00", bal)))
    st = pdf_layout.read_statement([page])
    assert st is not None
    assert st.issues == []
    assert [(r["txn_date"], r["debit_paise"], r["credit_paise"]) for r in st.rows] == [
        ("2026-11-02", 0, 500000), ("2026-11-03", 200000, 0)]
    assert all(c["ok"] for c in st.checks)

"""Rarer layouts (task 13.3): newest-first files whose days run the other way, a file of one day, rows that
agree on date, amount and balance, narrations continued on their own rows, and a notice under the data.
Every file is invented; none is a real statement."""
import io
from dataclasses import replace
from datetime import date

import pytest
from openpyxl import load_workbook

from app import checks, parsers, sheets
from tests.conftest import expected, got
from tests.fixtures import statements as s

SAME_DAY = ["hdfc_same_day.xlsx", "hdfc_same_day_desc.xlsx", "hdfc_same_day_days_desc.xlsx"]
FIRST_ROW = 6  # the spreadsheet row of the first data row in edge_xlsx files


def statement(data: bytes) -> sheets.Statement:
    st = sheets.read_statement(data)
    assert st is not None
    return st


def chain(st: sheets.Statement) -> dict:
    return next(c for c in st.checks if c["name"] == "balance chain")


# --- descending statements ---

@pytest.mark.parametrize("name", SAME_DAY)
def test_every_way_of_listing_the_same_rows_reads_the_same_and_chains(fx, name):
    rows = s.same_day_rows()
    df, bank = parsers.parse_file(name, fx[name])
    assert bank == "HDFC"
    assert sorted(got(df)) == sorted(expected(rows))
    assert df.debit_paise.sum() == sum(r.dr for r in rows) and df.credit_paise.sum() == sum(r.cr for r in rows)
    assert checks.balance_breaks(df) == []
    st = statement(fx[name])
    assert st.ok and chain(st)["got"] == 0
    assert st.opening == s.EDGE_OPENING  # worked back from the first row in true order


def test_a_file_of_one_day_newest_first_chains(fx):
    df, _ = parsers.parse_file("hdfc_one_day_desc.xlsx", fx["hdfc_one_day_desc.xlsx"])
    assert len(df) == 3
    assert checks.balance_breaks(df) == []
    assert statement(fx["hdfc_one_day_desc.xlsx"]).ok


def test_a_wrong_balance_in_a_newest_first_file_is_still_reported():
    rows = s.newest_day_first(s.same_day_rows())
    rows[2] = replace(rows[2], bal=rows[2].bal + 100)  # the refund: written third
    data = s.edge_xlsx(rows)
    st = statement(data)
    assert not st.ok
    reported = chain(st)["rows"]
    assert len(reported) == 2 and FIRST_ROW + 2 in reported  # the altered row, and the one that no longer follows
    df, _ = parsers.parse_file("x.xlsx", data)
    assert len(checks.balance_breaks(df)) == 2


def test_a_wrong_balance_in_one_day_does_not_make_the_other_days_break():
    rows = s.same_day_rows()[::-1]
    rows[4] = replace(rows[4], bal=rows[4].bal + 100)  # one cafe payment on the first day
    st = statement(s.edge_xlsx(rows))
    assert len(chain(st)["rows"]) <= 2


# --- same-day rows ---

def test_rows_that_agree_on_date_amount_and_balance_are_all_read(fx):
    df, _ = parsers.parse_file("hdfc_same_day.xlsx", fx["hdfc_same_day.xlsx"])
    key = [(r.txn_date, r.debit_paise, r.credit_paise, r.balance_paise) for r in df.itertuples()]
    assert len(key) == 7 and len(set(key)) == 6  # the two payments taken from the same balance are two rows, one key
    assert [r.description for r in df.itertuples()].count("UPI-TEST CAFE ONE-PAYMENT") == 2


def test_rows_without_any_balance_are_read_and_the_check_does_not_run():
    rows = s.same_day_rows()[:3]
    st = statement(s.edge_xlsx(rows, balances=False))
    assert len(st.rows) == 3 and st.ok
    assert all(r["balance_paise"] is None for r in st.rows)
    df = st.frame()
    assert checks.balance_breaks(df) == []


# --- narrations continued on their own rows ---

def test_a_narration_continued_over_several_rows_is_joined_and_the_amounts_stay_in_their_columns(fx):
    st = statement(fx["hdfc_wrapped.xlsx"])
    rows = s.same_day_rows()
    assert [r["description"] for r in st.rows][0] == "UPI-TEST CAFE ONE-PAYMENT WRAPPED SECOND LINE AND A THIRD 1,234.50 DR"
    assert st.rows[3]["description"] == "IMPS-TEST SHOP-PAYMENT REST"
    assert len(st.rows) == len(rows) and st.ok and not st.issues
    assert [(r["debit_paise"], r["credit_paise"], r["balance_paise"]) for r in st.rows] == [(r.dr, r.cr, r.bal) for r in rows]


@pytest.mark.parametrize("blank", [False, True])
def test_a_notice_under_the_last_row_is_not_part_of_its_narration(blank):
    rows = s.same_day_rows()
    st = statement(s.edge_xlsx(rows, notice="This is a computer generated statement.", blank_before_notice=blank))
    assert st.rows[-1]["description"] == rows[-1].narr
    assert st.ok


def test_an_unfamiliar_notice_after_a_blank_row_is_not_part_of_the_last_narration_either():
    rows = s.same_day_rows()
    st = statement(s.edge_xlsx(rows, notice="Queries? Write to the branch.", blank_before_notice=True))
    assert st.rows[-1]["description"] == rows[-1].narr


def test_a_continuation_after_a_blank_row_is_still_joined_when_more_rows_follow():
    rows = s.same_day_rows()[:2]
    data = s.edge_xlsx(rows, wrapped={0: []})
    # a blank row then a continuation line between the two rows
    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    assert ws is not None
    ws.insert_rows(FIRST_ROW + 1, 2)
    ws.cell(FIRST_ROW + 2, 2, "LATE CONTINUATION")
    buf = io.BytesIO()
    wb.save(buf)
    st = statement(buf.getvalue())
    assert len(st.rows) == 2 and st.rows[0]["description"] == rows[0].narr + " LATE CONTINUATION"
    assert st.ok


def test_dates_stay_text_free_of_the_continuation_rows():
    rows = s.same_day_rows()
    st = statement(s.edge_xlsx(rows, wrapped={2: ["MORE", "AND MORE"]}))
    assert [r["txn_date"] for r in st.rows] == [r.d.isoformat() for r in rows]
    assert st.rows[2]["description"].endswith("MORE AND MORE") and date.fromisoformat(st.rows[2]["txn_date"])


def test_a_continuation_of_a_row_that_could_not_be_read_is_not_given_to_another_row():
    rows = s.same_day_rows()[:3]
    data = s.edge_xlsx(rows, wrapped={0: ["BELONGS TO ROW ONE"], 1: ["BELONGS TO ROW TWO"]})
    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    assert ws is not None
    ws.cell(FIRST_ROW, 5, 250.123)  # a third decimal place: the first row cannot be read
    buf = io.BytesIO()
    wb.save(buf)
    st = statement(buf.getvalue())
    assert len(st.issues) == 1 and f"row {FIRST_ROW}" in st.issues[0]
    assert len(st.rows) == 2
    assert st.rows[0]["description"].endswith("BELONGS TO ROW TWO")
    assert all("ROW ONE" not in r["description"] for r in st.rows)


# --- the same, in PDF (best effort for every bank, so only the rows and the chain are pinned) ---

PDFS = [("hdfc", s.hdfc_pdf, s.hdfc_rows), ("indian", s.indian_pdf, s.indian_rows), ("sbi", s.sbi_pdf, s.sbi_rows),
        ("union", s.union_pdf, s.union_rows), ("bob", s.bob_pdf, s.bob_rows)]


@pytest.mark.parametrize("how", ["newest_first", "days_newest_first"])
@pytest.mark.parametrize(("bank", "make_pdf", "make_rows"), PDFS, ids=[p[0] for p in PDFS])
def test_a_pdf_listed_newest_first_reads_the_same_rows_and_chains(bank, make_pdf, make_rows, how):
    rows = make_rows()
    listed = rows[::-1] if how == "newest_first" else s.newest_day_first(rows)
    df, _ = parsers.parse_file(f"{bank}.pdf", make_pdf(listed))
    assert sorted(got(df)) == sorted(expected(rows))
    assert checks.balance_breaks(df) == []

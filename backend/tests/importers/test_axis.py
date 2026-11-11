"""Axis Bank, read from the layout of a sample statement: a ruled table of Tran Date, Chq No, Particulars, Debit, Credit,
Balance and a branch code, `.00` for zero, a balance that can be negative, and TRANSACTION TOTAL and CLOSING BALANCE lines
to check against. Invented data."""
import pandas as pd
import pytest

from app import checks, parsers, sheets
from app.money import to_paise
from tests.conftest import expected, got
from tests.fixtures import statements as s


def parse(fx: dict[str, bytes], name: str) -> tuple[pd.DataFrame, str | None]:
    return parsers.parse_file(name, fx[name])


def failed(df: pd.DataFrame) -> list[str]:
    return [c["name"] for c in df.attrs["checks"] if not c["ok"]]


def check_names(df: pd.DataFrame) -> set[str]:
    return {c["name"] for c in df.attrs["checks"]}


@pytest.mark.parametrize("name", ["axis.pdf", "axis_statement.xlsx"])
def test_rows_are_exact_in_paise_and_the_balance_chain_holds(fx, axis_rows, name):
    df, bank = parse(fx, name)
    assert bank == "Axis"
    assert got(df) == expected(axis_rows)
    assert df.debit_paise.tolist() == [r.dr for r in axis_rows]
    assert df.credit_paise.tolist() == [r.cr for r in axis_rows]
    assert df.balance_paise.tolist() == [r.bal for r in axis_rows]
    assert checks.balance_breaks(df) == []
    assert df.attrs["issues"] == []
    assert failed(df) == []


@pytest.mark.parametrize("name", ["axis.pdf", "axis_statement.xlsx"])
def test_the_opening_balance_printed_as_dot_zero_zero_is_zero(fx, name):
    df, _ = parse(fx, name)
    assert df.attrs["opening_paise"] == 0


@pytest.mark.parametrize("name", ["axis.pdf", "axis_statement.xlsx"])
def test_the_first_row_takes_the_balance_below_zero(fx, name):
    df, _ = parse(fx, name)
    assert df.balance_paise.iloc[0] == -7_100_000 and df.debit_paise.iloc[0] == 7_100_000


@pytest.mark.parametrize("name", ["axis.pdf", "axis_statement.xlsx"])
def test_transaction_total_and_closing_balance_are_checked(fx, name):
    df, _ = parse(fx, name)
    assert {"footer debits", "footer credits", "footer closing"} <= check_names(df)
    assert df.attrs["controls"]["closing"] == s.axis_totals(s.axis_rows())[2]


def test_a_row_left_out_of_the_pdf_fails_the_footer_checks(fx, axis_rows):
    df, _ = parsers.parse_file("axis.pdf", s.axis_pdf(axis_rows[:-1], footer_of=axis_rows))
    assert failed(df) == ["footer credits", "footer closing"]  # the row left out is a credit, so the debits still add up


def test_the_branch_code_after_the_balance_is_not_part_of_any_narration(fx, axis_rows):
    df, _ = parse(fx, "axis.pdf")
    assert df.description.tolist() == [r.narr for r in axis_rows]


def test_a_branch_code_printed_within_a_word_space_of_the_balance_is_still_not_part_of_it(axis_rows):
    df, bank = parsers.parse_file("axis.pdf", s.axis_pdf(axis_rows, branch_x=493))
    assert bank == "Axis"
    assert got(df) == expected(axis_rows)
    assert df.attrs["issues"] == [] and failed(df) == []


def test_the_cheque_number_is_the_reference_and_the_others_come_from_the_narration(fx):
    df, _ = parse(fx, "axis.pdf")
    refs = dict(zip(df.description, df.ref_no))
    assert refs["CLG/TEST PAYEE ONE"] == "000123"
    assert refs["UPI/P2A/426400000001/TEST PERSON ONE/Rent share"] == "426400000001"
    assert refs["IMPS/P2A/426400000003/TEST PERSON TWO/Dinner"] == "426400000003"
    assert refs["CWDR/TEST BRANCH ATM/000321"] is None


def test_a_narration_wrapped_over_lines_is_joined_at_the_wrap(fx):
    df, _ = parse(fx, "axis.pdf")
    assert "UPI/P2M/426400000002/TEST SHOP ONE/shop1@testbank/Groceries and household things" in set(df.description)


def test_the_closing_line_and_the_notes_under_the_table_stay_out_of_the_last_row(fx, axis_rows):
    df, _ = parse(fx, "axis.pdf")
    assert df.description.iloc[-1] == axis_rows[-1].narr


def test_the_profile_names_the_bank_as_the_fallback_does():
    assert [p.name for p in sheets.load_profiles() if p.name == "Axis"] == ["Axis"]
    assert parsers.detect_bank("Statement of Axis Account No :1") == "Axis"


@pytest.mark.parametrize("text, paise", [(".00", 0), (".50", 50), ("-71000.00", -7_100_000), ("71000.00", 7_100_000), ("0.00", 0)])
def test_money_reads_an_amount_with_no_digit_before_the_point(text, paise):
    assert to_paise(text) == paise

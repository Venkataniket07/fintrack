import pytest

from app.tools import review


@pytest.mark.parametrize("name", ["indian_bank.pdf", "hdfc.pdf", "sbi.pdf", "hdfc.xlsx"])
def test_report_for_a_clean_statement_has_no_problems(fx, tmp_path, name):
    f = tmp_path / name
    f.write_bytes(fx[name])
    html = review.main([str(f), "--out", str(tmp_path / "r")]).read_text(encoding="utf-8")
    assert "No problems found." in html


def test_report_for_a_pdf_shows_the_raw_page_text(fx, tmp_path):
    f = tmp_path / "indian_bank.pdf"
    f.write_bytes(fx["indian_bank.pdf"])
    html = review.main([str(f), "--out", str(tmp_path / "r")]).read_text(encoding="utf-8")
    assert "Raw page text" in html and "Page 2" in html


def test_report_flags_rows_the_parser_missed():
    """A PDF with more date-led lines than parsed rows is called out (F11); the parser itself no longer drops any."""
    from tests.fixtures import make

    data = make.files()["hdfc.pdf"]
    df, bank, pages = review.build("hdfc.pdf", data)
    html = review.render("hdfc.pdf", df.iloc[:-1], bank, pages)
    assert "date-led lines but" in html


def test_report_flags_a_balance_break_and_both_sides_set():
    """What the report shows when a row is wrong (F1), on a parsed frame with one amount corrupted."""
    from tests.fixtures import make

    df, bank, pages = review.build("indian_bank.pdf", make.files()["indian_bank.pdf"])
    df.loc[3, "credit"] = df.loc[3, "debit"]
    df.loc[3, "credit_paise"] = df.loc[3, "debit_paise"]
    html = review.render("indian_bank.pdf", df, bank, pages)
    assert "debit+credit" in html and "balance breaks" in html

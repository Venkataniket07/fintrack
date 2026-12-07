"""How a generic bank word such as BILLPAY is classified: whole word, either case, and the earlier category wins, in both
engines. Own small category set and invented narrations, so editing categories.yaml never moves it."""

import pytest

from app.categorize import Categories, categorize, parse_categories
from app.narration import parse
from app.rules.engine import compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories

CARD = "  - {key: card, label: Card bill, kind: transfer, keywords: [billpay, amex]}\n"
BILLS = "  - {key: bills, label: Bills, kind: expense, keywords: [electricity, broadband]}\n"


def cats(*entries: str) -> Categories:
    return parse_categories("categories:\n" + "".join(entries))


def both(c: Categories, text: str, direction: str = "debit") -> tuple[str | None, str | None]:
    n = parse(text)
    return categorize(n, direction, c)[0], compile_rules(ruleset_from_categories(c)).classify(
        build_facts(n, direction, 10000, 1, "2026-01-01")).key


@pytest.mark.parametrize("text, hit", [
    ("BILLPAY DR-TESTBOARD-GENERIC", True),
    ("billpay test generic", True),
    ("Test-BillPay-Generic", True),
    ("BILLPAYMENT TEST GENERIC", False),
    ("BILL PAY TEST GENERIC", False),
    ("BILLPAY123 TEST GENERIC", False),
    ("UPI-BILLPAY-TESTVPA@YBL-YESB0YBLUPI-428157026989-NOTE", True),
    ("UPI-TEST SHOP-TESTVPA@YBL-YESB0YBLUPI-428157026989-BILLPAY", False),  # a note is never read
])
def test_the_keyword_is_a_whole_word_in_either_case_and_both_engines_agree(text: str, hit: bool) -> None:
    assert both(cats(CARD), text) == (("card", "card") if hit else (None, None))


def test_the_category_listed_first_takes_a_row_that_two_categories_match() -> None:
    row = "BILLPAY TEST ELECTRICITY"
    assert both(cats(CARD, BILLS), row) == ("card", "card")
    assert both(cats(BILLS, CARD), row) == ("bills", "bills")
    assert both(cats(CARD, BILLS), row, "credit") == ("card", "card")  # a transfer is on either side

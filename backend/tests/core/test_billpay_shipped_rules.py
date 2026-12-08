"""The shipped categories.yaml on BILLPAY, the bank's generic bill-payment word: only a card-specific form is a credit card
bill, and an ordinary bill is not. Invented narrations; both engines must agree on every row.

A manual category surviving a rules run is covered in tests/repo/test_rules_apply.py (a manual row is never proposed and is
counted) and tests/core/test_rules_engine.py (no tree proposes over a manual row)."""

import pytest

from app.categorize import categorize, load_categories
from app.narration import parse
from app.rules.engine import compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories

CATS = load_categories()
ENGINE = compile_rules(ruleset_from_categories(CATS))


def both(text: str, direction: str = "debit") -> tuple[str | None, str]:
    n = parse(text)
    legacy = categorize(n, direction, CATS)
    d = ENGINE.classify(build_facts(n, direction, 10000, 1, "2026-01-01"))
    assert (d.key, d.source) == legacy, (text, direction)
    return legacy


@pytest.mark.parametrize("text", [
    "CARD BILLPAY TEST BANK",
    "BILLPAY CARD TEST BANK",
    "BILLPAY CC TEST BANK",
    "billpay cc test bank",
    "BILLPAY CREDIT CARD TEST BANK",  # already the credit card phrase
])
@pytest.mark.parametrize("direction", ["debit", "credit"])
def test_a_card_specific_billpay_is_a_credit_card_bill(text: str, direction: str) -> None:
    assert both(text, direction) == ("credit_card_payment", "rule")


@pytest.mark.parametrize("text, key", [
    ("BILLPAY DR-TESTBOARD-GENERIC", None),
    ("BILLPAY TEST ELECTRICITY BOARD", "bills_utilities"),
    ("BILLPAY TEST BROADBAND", "bills_utilities"),
    ("BILLPAY TEST AIRTEL POSTPAID", "bills_utilities"),
    ("BILLPAY 000123 REF", None),
    ("BILLPAYMENT TEST CARDHOLDER", None),
    ("BILLPAY CARDIO TEST", None),  # card is a whole word, not a prefix
])
def test_a_plain_billpay_is_never_a_credit_card_bill(text: str, key: str | None) -> None:
    assert both(text) == (key, "rule" if key else "none")


def test_a_credit_with_a_plain_billpay_utility_narration_is_not_a_credit_card_bill() -> None:
    assert both("BILLPAY TEST ELECTRICITY BOARD", "credit")[0] != "credit_card_payment"


def test_a_row_with_a_card_word_and_a_utility_word_goes_to_the_category_listed_first() -> None:
    keys = [c.key for c in CATS.items]
    assert keys.index("credit_card_payment") < keys.index("bills_utilities")
    assert both("BILLPAY CARD TEST ELECTRICITY") == ("credit_card_payment", "rule")
    assert both("BILLPAY TEST ELECTRICITY CC") == ("bills_utilities", "rule")  # not adjacent: no card phrase

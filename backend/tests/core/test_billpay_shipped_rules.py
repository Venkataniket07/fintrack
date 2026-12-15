"""The shipped categories.yaml on BILLPAY, the bank's generic bill-payment word: it is a credit card bill (it is listed
before bills_utilities and the owner's statements show it only on card bills). Invented narrations; both engines must agree
on every row.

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
    "IB BILLPAY DR-TESTBANK0000000000000000",
    "UPI-TESTAPP TESTBANK CC BILLPAY-000000000000",
    "BILLPAY TEST BANK",
    "billpay test bank",
])
@pytest.mark.parametrize("direction", ["debit", "credit"])
def test_billpay_is_a_credit_card_bill(text: str, direction: str) -> None:
    assert both(text, direction) == ("credit_card_payment", "rule")


@pytest.mark.parametrize("text", [
    "BILLPAYMENT TEST CARDHOLDER",  # billpay is a whole word, not a prefix
    "BILLPAY123 TEST GENERIC",
])
def test_billpay_inside_a_longer_word_is_not_a_credit_card_bill(text: str) -> None:
    assert both(text)[0] != "credit_card_payment"


def test_credit_card_bill_is_listed_before_bills_utilities() -> None:
    keys = [c.key for c in CATS.items]
    assert keys.index("credit_card_payment") < keys.index("bills_utilities")
    assert both("BILLPAY TEST ELECTRICITY") == ("credit_card_payment", "rule")

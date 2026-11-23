"""The facts a rule sees about a row."""

import dataclasses

import pytest

from app.categorize import _subject, words
from app.narration import parse
from app.rules.facts import Facts, build_facts

UPI = "UPI-SWIGGY-swiggy@ybl-HDFC0000001-428157026989-DINNER WITH FRIENDS"


def facts(text: str, **kw: object) -> Facts:
    args: dict[str, object] = {"direction": "debit", "amount_paise": 25000, "account_id": 7, "txn_date": "2026-04-05"}
    return build_facts(parse(text), **{**args, **kw})  # type: ignore[arg-type]


def test_a_rail_row_is_judged_on_its_counterparty_not_its_note() -> None:
    f = facts(UPI)
    assert f.subject == "swiggy swiggy"  # the name, then the VPA handle
    assert "dinner" not in f.subject
    assert f.narration == words(parse(UPI).text)
    assert f.payee == "swiggy"
    assert f.channel == "UPI"


def test_any_other_row_is_judged_on_its_whole_cleaned_narration() -> None:
    f = facts("INT.PD:01-04-2026 TO 30-06-2026")
    assert f.subject == f.narration
    assert f.payee is None and f.channel is None


@pytest.mark.parametrize("text", [UPI, "POS 000123 SWIGGY BANGALORE", "ATW-000123-TEST BRANCH ATM CASH", "", "   ",
                                  "UPI---@-", "NEFT CR-TEST0000001-ACME CORP-SALARY"])
def test_the_subject_is_the_one_the_legacy_engine_uses(text: str) -> None:
    n = parse(text)
    assert build_facts(n, "debit", 1, 1, "2026-01-01").subject == _subject(n).strip()


def test_the_row_fields_pass_through() -> None:
    f = facts(UPI, direction="credit", amount_paise=1, account_id=3, txn_date="2026-12-31")
    assert (f.direction, f.amount, f.account, f.date) == ("credit", 1, 3, "2026-12-31")


def test_a_resolved_payee_replaces_the_one_in_the_narration() -> None:
    assert facts(UPI, payee="Swiggy Instamart").payee == "swiggy instamart"
    assert facts(UPI, payee="  ").payee is None


def test_an_unknown_direction_is_refused() -> None:
    with pytest.raises(ValueError, match="direction"):
        facts(UPI, direction="sideways")


def test_facts_are_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        facts(UPI).amount = 1  # type: ignore[misc]

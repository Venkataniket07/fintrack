"""Rebuilds corpus.json from the legacy engine. Run only when a case is added on purpose:
`python -m tests.fixtures.rules_parity.make`. The file records what `categorize` returns today, so a
replacement engine can be held to it."""

import json
from pathlib import Path

from app.categorize import categorize, parse_categories
from app.narration import parse

HERE = Path(__file__).parent


def _upi(name: str, vpa: str, note: str) -> str:
    return f"UPI-{name}-{vpa}-HDFC0000001-428157026989-{note}"


def _cases() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def both(text: str) -> None:
        out.extend([(text, "debit"), (text, "credit")])

    for name in ("SWIGGY", "ZOMATO", "PIZZA HUT", "BIGBASKET", "BLINKIT", "GROCERY STORE", "NETFLIX", "SPOTIFY",
                 "CRED", "CREDIT CARD", "BILLPAY", "ZERODHA", "ICCL", "PAYROLL", "BAJAJ FINANCE"):
        both(_upi(name, name.replace(" ", "").lower() + "@ybl", "ORDER"))
        both(f"{name} 000123 REF")  # a non-rail row: the whole narration is searched
    # a keyword in the note, or only in a part of a word, matches nothing on a rail
    both(_upi("TEST PERSON", "person@oksbi", "SWIGGY ORDER"))
    both(_upi("SWIGGYZ LTD", "other@ybl", "ORDER"))
    both(_upi("TEST PERSON", "swiggy@oksbi", "DINNER"))  # the VPA handle is part of the subject
    both(_upi("PIZZA", "pizza@ybl", "ORDER"))  # half of a phrase
    both(_upi("PIZZA HUT", "ph@ybl", "ORDER"))
    both("NEFT CR-TEST0000001-ACME CORP-SALARY CREDIT JUN")
    both("NEFT-TEST0000001-ACME CORP-PAYROLL")
    both("INT.PD:01-04-2026 TO 30-06-2026")
    both("INTEREST CREDIT")
    both("ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL")
    both("ATM WDL TEST BRANCH 000321")
    both("NACH0000000000000001 SOME LENDER")
    both("ACH D- BAJAJ FINANCE LTD-EMI 001")
    both("NEFT-TEST0000001-TEST PERSON-RENT")
    both("RTGS-TEST0000001-TEST PERSON-LOAN")
    both("IMPS-428200000001-TEST USER-INDB-XXXXXXX1234-SELF TRANSFER")
    both("NEFT-TEST0000001-ZOMATO LTD-REFUND")  # a channel category, then a merchant on a bank transfer
    both("NEFT-TEST0000001-BIGBASKET LTD-REFUND")
    both("POS 000123 SWIGGY BANGALORE")
    both("CHEQUE DEPOSIT 000045")
    both("")
    both("   ")
    both("UPI---@-")
    both("UPI-SWIGGY-SWIGGY@YBL-HDFC0000001-428157026989-ORDER-EXTRA-FIELD-NOTE")
    both("upi-swiggy-swiggy@ybl-hdfc0000001-428157026989-order")  # lower case
    both("UPI-S W I G G Y-X@YBL-HDFC0000001-428157026989-ORDER")
    return out


def build() -> list[dict[str, str | None]]:
    cats = parse_categories((HERE / "categories.yaml").read_text(encoding="utf-8"))
    rows = []
    for text, direction in _cases():
        key, source = categorize(parse(text), direction, cats)
        rows.append({"text": text, "direction": direction, "key": key, "source": source})
    return rows


if __name__ == "__main__":
    (HERE / "corpus.json").write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

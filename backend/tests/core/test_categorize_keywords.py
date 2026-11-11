"""Keywords added to the shipped categories.yaml, one invented narration each, and a few rows that must keep
their category. Brand names are public; every other name is invented."""

import pytest

from app.categorize import Categories, categorize, load_categories
from app.narration import parse


@pytest.fixture(scope="module")
def cats() -> Categories:
    return load_categories()


def upi(name: str, handle: str = "TESTSHOP") -> str:
    return f"UPI-{name}-{handle}@YBL-YESB0YBLUPI-428157026989-ORDER"


CASES = [
    # bank wording on rows that are not a UPI payment
    ("SWEEP TRF CREDT TEST BRANCH", "credit", "auto_sweep"),
    ("SWEEP TFR TO DEPOSIT TEST BRANCH", "debit", "auto_sweep"),
    ("ACH D- CANFINHOMESLTD-TEST 001", "debit", "loan_emi"),
    ("TEST CARD BILLPAY TEST BANK", "debit", "credit_card_payment"),
    ("TEST NEFT REVERSED FOR TEST SHOP", "credit", "refund"),
    ("RVSL OF TEST TXN", "credit", "refund"),
    ("CHQ BOOK ISSUE TEST", "debit", "bank_charges"),
    ("STAMP DUTY TEST", "debit", "bank_charges"),
    # investments
    (upi("TEST", "CPMYCAMSIPRUMF"), "debit", "investments"),
    (upi("ANGEL ONE LIMITED"), "debit", "investments"),
    (upi("HDFC SECURITIES"), "debit", "investments"),
    (upi("NIPPON INDIA TEST"), "debit", "investments"),
    # loans and insurance
    (upi("TATA CAPITAL FINANCIAL SERVICES"), "debit", "loan_emi"),
    (upi("LIC HOUSING TEST"), "debit", "loan_emi"),
    (upi("BAJAJ ALLIANZ LIFE"), "debit", "insurance"),
    (upi("NIVA BUPA HEALTH"), "debit", "insurance"),
    (upi("ICICI LOMBARD GENERAL"), "debit", "insurance"),
    # groceries and food
    (upi("AVENUE SUPERMARTS LTD"), "debit", "groceries"),
    (upi("SUPERMARTSLT"), "debit", "groceries"),
    (upi("AVENUE MART"), "debit", "groceries"),
    (upi("AVENUEMART"), "debit", "groceries"),
    (upi("CCAVENUE"), "debit", None),
    (upi("MILKBASKET"), "debit", "groceries"),
    (upi("COUNTRY DELIGHT"), "debit", "groceries"),
    (upi("TEST TIFFIN CENTRE"), "debit", "food_dining"),
    (upi("TEST BAKERY"), "debit", "food_dining"),
    (upi("TEST FOODS PRIVATE LIMITED"), "debit", "food_dining"),
    (upi("HALDIRAMS"), "debit", "food_dining"),
    (upi("BARBEQUE NATION"), "debit", "food_dining"),
    # transport and travel
    (upi("JIO BP TEST"), "debit", "travel"),
    (upi("TEST PETROL PUMP"), "debit", "travel"),
    (upi("HPCL TEST OUTLET"), "debit", "travel"),
    (upi("INDIAN OIL TEST"), "debit", "travel"),
    ("POS 400000XXXXXX1234 SHELL TEST FUEL STATION", "debit", "travel"),
    (upi("UBER INDIA"), "debit", "transport"),
    (upi("TEST FASTAG"), "debit", "transport"),
    (upi("NAMMA YATRI"), "debit", "transport"),
    (upi("ABHIBUS"), "debit", "travel"),
    (upi("IXIGO"), "debit", "travel"),
    (upi("INDIAN RAILWAYS"), "debit", "travel"),
    (upi("APSRTC ONLINE"), "debit", "travel"),
    (upi("EASEMYTRIP"), "debit", "travel"),
    (upi("TEST AUTO SERV STATION"), "debit", "travel"),
    (upi("SPICEJET LIMITED"), "debit", "travel"),
    # bills, entertainment, health, education, shopping
    (upi("TGNPDCL"), "debit", "bills_utilities"),
    (upi("TATA POWER"), "debit", "bills_utilities"),
    (upi("HATHWAY CABLE"), "debit", "bills_utilities"),
    (upi("PVR CINEMAS"), "debit", "entertainment"),
    (upi("CINEPOLIS"), "debit", "entertainment"),
    (upi("TEST PHARMA"), "debit", "health"),
    (upi("TEST DENTAL"), "debit", "health"),
    (upi("PRACTO"), "debit", "health"),
    (upi("VEDANTU"), "debit", "education"),
    (upi("UPGRAD"), "debit", "education"),
    (upi("SNAPDEAL"), "debit", "shopping"),
    (upi("TATA CLIQ"), "debit", "shopping"),
    (upi("LENSKART"), "debit", "shopping"),
    (upi("IKEA INDIA"), "debit", "shopping"),
    # personal care, home, donations
    (upi("GREEN TRENDS UNISEX"), "debit", "personal_care"),
    (upi("HOUSEJOY"), "debit", "home_services"),
    (upi("UNICEF INDIA"), "debit", "gifts_donations"),
    # rows that keep the category they had
    (upi("SWIGGY", "SWIGGY"), "debit", "food_dining"),
    (upi("SWIGGY INSTAMART", "SWIGGY"), "debit", "groceries"),
    (upi("TEST PERSON ONE", "TESTPERSON1"), "debit", None),
    ("ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL", "debit", "cash_withdrawal"),
]


@pytest.mark.parametrize("text, direction, expected", CASES)
def test_the_keyword_decides_the_category(cats: Categories, text: str, direction: str, expected: str | None) -> None:
    assert categorize(parse(text), direction, cats)[0] == expected


def test_a_payee_that_is_only_a_note_is_not_read(cats: Categories) -> None:
    assert categorize(parse(upi("TEST PERSON ONE", "TESTPERSON1").replace("ORDER", "PHARMA TIFFIN FOODS")),
                      "debit", cats)[0] is None

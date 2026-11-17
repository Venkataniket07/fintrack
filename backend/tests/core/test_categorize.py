"""The rule engine against the shipped categories.yaml. Narrations are the synthetic fixture
rows (tests/fixtures/README.md) plus invented cases."""

import random

import pytest

from app.categorize import Categories, Category, _subject, categorize, load_categories, parse_categories
from app.narration import parse


@pytest.fixture(scope="module")
def cats() -> Categories:
    return load_categories()


def key(cats: Categories, text: str, direction: str) -> str | None:
    k, source = categorize(parse(text), direction, cats)
    assert source == ("none" if k is None else "rule")
    return k


FIXTURE_ROWS = [
    # HDFC
    ("UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER", "debit", "food_dining"),
    ("NEFT CR-ACME0000001-ACME CORP LTD-TEST USER ONE-SALARY JUN", "credit", None),  # salary is only in the remark
    ("UPI-RAVI KUMAR-RAVIK@OKAXIS-UTIB0000001-428157026990-RENT", "debit", None),
    ("ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL", "debit", "cash_withdrawal"),
    ("ACH D- BAJAJ FINANCE LTD-EMI 001", "debit", "loan_emi"),
    ("UPI-ZOMATO-ZOMATO@HDFCBANK-HDFC0000001-428157026991-ORDER", "debit", "food_dining"),
    ("IMPS-428200000001-TEST USER ONE-INDB-XXXXXXX1234-SELF TRANSFER", "debit", "fund_transfers"),  # until it is confirmed as a transfer
    ("UPI-AMAZON PAY-AMAZONPAY@APL-UTIB0000001-428157026992-ORDER", "debit", "shopping"),
    ("INT.PD:01-04-2026 TO 30-06-2026", "credit", "interest"),
    ("UPI-BIGBASKET-BIGBASKET@ICICI-ICIC0000001-428157026993-GROCERY", "debit", "groceries"),
    ("UPI-AMAZON PAY-AMAZONPAY@APL-UTIB0000001-428157026994-REFUND", "credit", "refund"),  # from a merchant
    ("UPI-NETFLIX-NETFLIX@AXISBANK-UTIB0000001-428157026996-SUBSCRIPTION", "debit", "entertainment"),
    ("UPI-AUTOPAY-ICCL-ICCLMF@YBL-YESB0YBLUPI-428157027000-COLLECT REQUEST FR", "debit", "investments"),
    # Indian Bank
    ("UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000001/Rent share", "credit", None),
    ("HDFC0000001/ZOMATO/XXXXX22222/zomato@hdfcbank/UPI/426100000002/UPI", "debit", "food_dining"),
    ("CASH DEP/TESTBRANCH/Deposit by SELF", "credit", "cash_deposit"),
    ("Txn Amt. 1,00,000.00 Charges. .59 /NEFT/ABCD/TESTN0000001 9876543210/Test Person//Fund Transfer", "debit", "fund_transfers"),
    ("NACH0000000000000001 CANFIN HOMES LTD DEP TFR", "debit", "loan_emi"),
    ("UTIB0000001/CRED Club/XXXXX33333/cred.club@axisb/UPI/426100000003/Payment", "debit", "credit_card_payment"),
    ("INTEREST CREDIT", "credit", "interest"),
    ("ICIC0000001/Swiggy Instamart/XXXXX44444/swiggy@icici/UPI/426100000004/Groceries", "debit", "groceries"),
    ("SBIN0000001/TEST PERSON TWO/XXXXX55555/person2@oksbi/UPI/426100000006/Dinner", "debit", None),
    ("ATM WDL TEST BRANCH 000321", "debit", "cash_withdrawal"),
    ("KKBK0000001/HDFC Ergo General Insurance Co/XXXXX /hdfcergo.bdpg@hdfcbank/UPI/426100000007/Premium", "debit",
     "insurance"),
    # SBI
    ("DEP TFR   IMPS/412300000001/TESTONE-XX001-TBNK", "credit", None),
    ("DEBIT   ACHDr NACH00000000000001 TESTLENDER", "debit", None),
    ("DEP TFR   UPI/CR/412400000002/TESTPERSON/TBNK/test@upi", "credit", None),
    ("CSH DEP (CDM)   CDM0000001TESTBR", "credit", "cash_deposit"),
    ("WDL TFR   UPI/DR/412400000003/TESTSHOP/TBNK/shop@upi", "debit", None),
    ("DEP TFR   NEFT*TEST0000001*TESTN00000000001*TEST PERSON TWO", "credit", None),
    ("SWEEP TFR DR   00000001 TO 00001 TESTBR", "debit", "auto_sweep"),
    ("DEBIT   ATMCard AMC  123456*7890", "debit", "bank_charges"),
    ("INTEREST CREDIT", "credit", "interest"),
    # everyday purposes: matched on the counterparty only, never on the note
    ("UPI-TEST UNISEX SALON-SALON1@OKTEST-TEST0000001-428157027001-HAIRCUT", "debit", "personal_care"),
    ("UPI-URBAN COMPANY-URBANCOMPANY@YBL-YESB0YBLUPI-428157027002-SERVICE", "debit", "home_services"),
    ("UPI-GIVEINDIA-GIVEINDIA@YBL-YESB0YBLUPI-428157027003-GIFT", "debit", "gifts_donations"),
    ("UPI-TEST PERSON THREE-PERSON3@OKTEST-TEST0000001-428157027004-SALON", "debit", None),
    ("UPI-TEST PERSON FOUR-PERSON4@OKTEST-TEST0000001-428157027005-DONATION", "debit", None),
]


@pytest.mark.parametrize("text, direction, expected", FIXTURE_ROWS)
def test_fixture_rows(cats: Categories, text: str, direction: str, expected: str | None) -> None:
    assert key(cats, text, direction) == expected


# Cases the categoriser once got wrong, each as a passing test.
@pytest.mark.parametrize("text, direction, expected", [
    # notes are free text: "RENT" or "EMI" in a note makes nothing rent or a loan
    ("UPI-TEST LANDLORD-LANDLORD1@OKAXIS-UTIB0000001-428157027010-RENT", "debit", None),
    ("UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000010/Rent share", "credit", None),
    ("DEP TFR   IMPS/412300000010/TESTONE-XX001-TBNK/EMI 00001 TESTBR", "credit", None),
    ("IMPS-428200000010-TEST PERSON TWO-UBIN-XXXXXXX2222-EMI JULY", "debit", "fund_transfers"),
    ("UPI-TEST PERSON TWO-PERSON2@OKSBI-SBIN0000001-428157027011-SWIGGY DINNER", "debit", None),
    # cash deposits are cash moving in, not income
    ("CASH DEP/TESTBRANCH/Deposit by SELF", "credit", "cash_deposit"),
    ("CSH DEP (CDM)   CDM0000001TESTBR", "credit", "cash_deposit"),
    # an amount inside the narration is text: "Charges" there is not a bank charge
    ("Txn Amt. 3,35,350.00 Charges. 5.90 /NEFT/ABCD/TESTN0000002 9876543210/Test Person//Fund Transfer", "debit",
     "fund_transfers"),
    # a column header that leaked into a row is not a transaction of any kind
    ("Date Transaction Details Debits Credits Balance", "debit", None),
    ("Date Narration Chq./Ref.No. Value Dt Withdrawal Amt. Deposit Amt. Closing Balance", "credit", None),
])
def test_f5_cases(cats: Categories, text: str, direction: str, expected: str | None) -> None:
    assert key(cats, text, direction) == expected


def test_whole_words_only(cats: Categories) -> None:
    assert key(cats, "UPI-SWIGGYX-SWIGGYX@YBL-YESB0YBLUPI-428157027020-ORDER", "debit") is None
    assert key(cats, "UPI-OLAF STORES-OLAF@YBL-YESB0YBLUPI-428157027021-ORDER", "debit") is None  # not 'ola'
    assert key(cats, "UPI-OLA-OLACABS@YBL-YESB0YBLUPI-428157027022-RIDE", "debit") == "transport"


def test_vpa_handle_counts_as_counterparty(cats: Categories) -> None:
    assert key(cats, "UPI-TEST STORE-ZOMATO.ORDER@HDFCBANK-HDFC0000001-428157027023-UPI", "debit") == "food_dining"


def test_kind_decides_the_side() -> None:
    cats = parse_categories("""
refund_category: refund
categories:
  - {key: salary, label: Salary, kind: income, keywords: [salary]}
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
  - {key: sip, label: SIP, kind: investment, keywords: [testfund]}
  - {key: refund, label: Refund, kind: income, keywords: [refund]}
""")
    def k(text: str, direction: str) -> str | None:
        return categorize(parse(text), direction, cats)[0]
    assert k("SALARY CREDIT", "credit") == "salary"
    assert k("SALARY CREDIT", "debit") is None  # income is never a debit
    assert k("UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER", "debit") == "food"
    assert k("UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER", "credit") == "refund"
    assert k("UPI-TESTFUND-TESTFUND@YBL-YESB0YBLUPI-428157026989-SIP", "debit") == "sip"
    assert k("UPI-TESTFUND-TESTFUND@YBL-YESB0YBLUPI-428157026989-REDEEM", "credit") == "sip"  # both sides


def test_first_match_wins_and_no_refund_category() -> None:
    cats = parse_categories("""
categories:
  - {key: groceries, label: Groceries, kind: expense, keywords: [instamart]}
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
""")
    n = parse("ICIC0000001/Swiggy Instamart/XXXXX44444/swiggy@icici/UPI/426100000004/Groceries")
    assert categorize(n, "debit", cats) == ("groceries", "rule")
    assert categorize(n, "credit", cats) == (None, "none")  # without refund_category a credit stays open


def test_every_shipped_category_can_match(cats: Categories) -> None:
    """Guards against a category whose keywords can never be seen: each one matches a narration built
    from its first keyword or channel."""
    for c in cats.items:
        direction = "credit" if c.kind == "income" else "debit"
        if c.channels or not c.keywords:
            continue  # channel categories are covered by the fixture rows; the rest are chosen by hand only
        assert key(cats, f"{c.keywords[0].upper()} TEST", direction) == c.key, c.key


def test_a_category_chosen_by_hand_only_matches_no_row() -> None:
    cats = parse_categories("""
categories:
  - {key: professional_services, label: Professional services, kind: expense}
""")
    assert categorize(parse("UPI-PROFESSIONAL SERVICES-PRO@OKTEST-TEST0000001-1-FEES"), "debit", cats) == (None, "none")


@pytest.mark.parametrize("text, direction, expected", [
    ("ACH C- TEST COMPANY LTD-FINAL DIV 001", "credit", "dividend"),
    ("ACH C- TEST COMPANY LTD-0000123", "credit", "dividend"),
    ("ACH C-TEST COMPANY LTD", "credit", "dividend"),
    ("ACHCr/TEST COMPANY LTD/000123", "credit", "dividend"),
    ("ACH D- TEST COMPANY LTD-0000123", "debit", None),  # the debit side is not income
    ("NEFT CR-ACME0000001-TEST COMPANY LTD-TEST USER ONE-NOTE", "credit", None),
])
def test_an_ach_credit_is_a_dividend(cats: Categories, text: str, direction: str, expected: str | None) -> None:
    assert key(cats, text, direction) == expected


@pytest.mark.parametrize("text", ["NEFT DR-TEST0000001-TEST PERSON ONE-NOTE", "RTGS DR-TEST0000001-TEST PERSON ONE-NOTE",
                                  "IMPS-412345678901-TEST PERSON ONE-TEST-XXXX1234-NOTE"])
def test_a_bank_transfer_debit_that_no_keyword_matches_is_a_fund_transfer(cats: Categories, text: str) -> None:
    assert key(cats, text, "debit") == "fund_transfers"


def test_a_bank_transfer_debit_with_a_matching_keyword_keeps_its_category(cats: Categories) -> None:
    assert key(cats, "NEFT DR-TEST0000001-HDFC LIFE INSURANCE-NOTE", "debit") == "insurance"


def test_fund_transfers_is_for_bank_transfer_debits_only(cats: Categories) -> None:
    assert key(cats, "UPI-TEST PERSON-TEST@YBL-YESB0YBLUPI-428157026990-NOTE", "debit") is None
    assert key(cats, "NEFT CR-ACME0000001-TEST PERSON ONE-TEST USER ONE-NOTE", "credit") is None  # not a refund


def test_fund_transfers_is_the_last_category(cats: Categories) -> None:
    assert cats.items[-1].key == "fund_transfers"


def literal_categorize(text: str, direction: str, cats: Categories) -> str | None:
    """The rule as first written: every keyword searched for as ` keyword ` in the row's text."""
    n = parse(text)
    subject = _subject(n)
    sides = {"income": ("credit",), "expense": ("debit",), "transfer": ("debit", "credit"),
             "investment": ("debit", "credit")}

    def hit(c: Category, channel: str | None) -> bool:
        return (channel is not None and channel in c.channels) or any(f" {k} " in subject for k in c.keywords)

    for c in cats.items:
        if direction in sides[c.kind] and hit(c, n.channel):
            return c.key
    if direction == "credit" and cats.refund_key is not None and any(c.kind == "expense" and hit(c, None) for c in cats.items):
        return cats.refund_key
    return None


def test_looking_words_up_by_set_gives_the_same_category_as_scanning_each_keyword(cats: Categories) -> None:
    """Seeded mixes of the shipped keywords, phrases and filler, in every channel layout, on both sides."""
    rng = random.Random(7)
    vocab = [k for c in cats.items for k in c.keywords] + ["ravi", "kumar", "order", "payment", "int", "pd", "x1"]
    layouts = ["UPI-{}-{}@ybl-YESB0YBLUPI-428157026989-{}", "NEFT CR-ACME0000001-{}-{}-{}", "{} {} {}",
               "ATM WDL {} {} {}", "IMPS-428200000001-{}-INDB-XXXXXXX1234-{}-{}"]
    for _ in range(3000):
        pick = lambda: " ".join(rng.choice(vocab) for _ in range(rng.randint(1, 3))).upper()  # noqa: E731
        text = rng.choice(layouts).format(pick(), pick().replace(" ", ""), pick())
        direction = rng.choice(["debit", "credit"])
        assert categorize(parse(text), direction, cats)[0] == literal_categorize(text, direction, cats), (text, direction)

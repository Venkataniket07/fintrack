"""Narration cleanup: channel, cleaned counterparty name and alias keys. Invented narrations
in the layouts of docs/format-notes.md."""

import pytest

from app.narration import Narration, parse

# One counterparty as each bank and format writes it. Each must give one cleaned name.
SENDER = [
    "UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000001/Rent share",  # Indian Bank PDF
    "UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000002/Rent share/Remark:JULY",  # + remark
    "INR UBIN0000001/TEST SENDER ONE INR/XXXXX11111/sender1@axl/UPI/426100000003/Gift",  # stray INR
    "UBIN0000001TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000004/Gift",  # IFSC glued to the name
    "Txn Amt. 5,000.00 Charges. .00 /NEFT/UBIN/UBINN0000009 9876543210/TEST SENDER ONE//Gift",  # amount text inside the narration
    "UPI-TEST SENDER ONE-SENDER1@AXL-UBIN0000001-428157026997-PAYMENT",  # HDFC
    "UPI-TEST SENDER ONE-9876543210-SENDER1@AXL-UBIN0000001-428157026998-PAYMENT",  # HDFC, with a phone
    "IMPS-428200000002-TEST SENDER ONE-UBIN-XXXXXXX1111-GIFT",  # HDFC
    "NEFT CR-UBIN0000001-TEST SENDER ONE-TEST USER ONE-UBINN52026070100001",  # HDFC
    "DEP TFR   UPI/CR/412400000009/TEST SENDER ONE/UBIN/sender1@axl",  # SBI
    "DEP TFR   IMPS/412300000009/TEST SENDER ONE-XX111-UBIN/EMI 00001 TESTBR",  # SBI, note after the bank
    "DEP TFR   NEFT*UBIN0000001*UBINN00000000009*TEST SENDER ONE",  # SBI
]


@pytest.mark.parametrize("text", SENDER)
def test_one_counterparty_one_name(text: str) -> None:
    assert parse(text).name == "Test Sender One"


def test_vpa_and_masked_account_are_alias_keys() -> None:
    assert {parse(t).vpa for t in SENDER if "@" in t} == {"sender1@axl"}
    assert all(parse(t).vpa is None for t in SENDER if "@" not in t)
    assert parse(SENDER[0]).account_no == "XXXXX11111"
    assert parse(SENDER[7]).account_no == "XXXXXXX1111"
    assert parse(SENDER[10]).account_no is None  # 3 visible digits identify no one


def test_a_upi_id_with_a_numbered_suffix_is_kept_whole() -> None:
    """`<number>-2@bank` is one UPI ID. Cut at the '-' it became `2@bank`, which every such person shares."""
    one = parse("UPI-TEST PERSON ONE-9000000001-2@AXL-UBIN0000001-428157026001-PAYMENT FROM PHONE")
    two = parse("UPI-TEST PERSON TWO-9000000002-2@AXL-UBIN0000001-428157026002-PAYMENT FROM PHONE")
    assert one.vpa == "9000000001-2@axl"
    assert two.vpa == "9000000002-2@axl"
    assert (one.name, two.name) == ("Test Person One", "Test Person Two")
    assert one.text == "UPI TEST PERSON ONE PAYMENT FROM PHONE"


def test_a_phone_field_before_a_whole_upi_id_is_not_joined_to_it() -> None:
    assert parse("UPI-TEST PERSON ONE-9000000001-9000000001@YBL-UBIN0000001-428157026003-GIFT").vpa == "9000000001@ybl"
    assert parse("UPI-TEST PERSON ONE-9000000001-PERSON1@YBL-UBIN0000001-428157026004-GIFT").vpa == "person1@ybl"


@pytest.mark.parametrize("text, channel", [
    ("UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER", "UPI"),
    ("HDFC0000001/ZOMATO/XXXXX22222/zomato@hdfcbank/UPI/426100000002/UPI", "UPI"),
    ("WDL TFR   UPI/DR/412400000003/TESTSHOP/TBNK/shop@upi", "UPI"),
    ("TRANSFER TO 4000000001 UPI/426100000008/XX12/Remark:ATM CASH", "UPI"),  # a remark never decides
    ("IMPS-428200000001-TEST USER ONE-INDB-XXXXXXX1234-SELF TRANSFER", "IMPS"),
    ("DEP TFR   IMPS/412300000001/TESTONE-XX001-TBNK", "IMPS"),
    ("NEFT CR-ACME0000001-ACME CORP LTD-TEST USER ONE-SALARY JUN", "NEFT"),
    ("DEP TFR   NEFT*TEST0000001*TESTN00000000001*TEST PERSON TWO", "NEFT"),
    ("RTGS CR-ACME0000001-ACME CORP LTD-TEST USER ONE-ACMER52026070100001", "RTGS"),
    ("ACH D- BAJAJ FINANCE LTD-EMI 001", "NACH"),
    ("DEBIT   ACHDr NACH00000000000001 TESTLENDER", "NACH"),
    ("NACH0000000000000001 CANFIN HOMES LTD DEP TFR", "NACH"),
    ("CSH DEP (CDM)   CDM0000001TESTBR", "CDM"),
    ("CASH DEP/TESTBRANCH/Deposit by SELF", "CASH"),
    ("ATM WDL TEST BRANCH 000321", "ATM"),
    ("ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL", "ATM"),
    ("NWD-000123-TEST BANK ATM", "ATM"),
    ("DEBIT   ATMCard AMC  123456*7890", None),  # a card fee, not cash
    ("INTEREST CREDIT", None),
    ("SWEEP TFR DR   00000001 TO 00001 TESTBR", None),
    ("INT.PD:01-04-2026 TO 30-06-2026", None),
])
def test_channel(text: str, channel: str | None) -> None:
    assert parse(text).channel == channel


@pytest.mark.parametrize("text, name", [
    ("UPI-RAVI KUMAR-RAVIK@OKAXIS-UTIB0000001-428157026990-RENT", "Ravi Kumar"),  # the note is not the name
    ("UPI-AUTOPAY-ICCL-ICCLMF@YBL-YESB0YBLUPI-428157027000-COLLECT REQUEST FR", "Autopay Iccl"),  # spans fields
    ("UPI-XXXXXXX4321-SBIN0000001-428157027004-RENT", None),  # paid to an account: no name, note ignored
    # The bank cut the UPI ID short, so there is no "@": the handle and the text after it are not the name.
    ("UPI-TEST SHOP SERVICES-SHOPSERVICES.BI MANDATE", "Test Shop Services"),
    ("UPI-TEST SHOP SERVICES-SHOPSERVICES.BECUTION TEST", "Test Shop Services"),
    ("UPI-TEST SHOP SERVICES-M.S.TRADERS", "Test Shop Services M S Traders"),  # a short first part is not a handle
    ("UPI-SHOPSERVICES.BI MANDATE", "Shopservices Bi Mandate"),  # the first field is always the name
    ("KKBK0000001/HDFC Ergo General Insurance Co/XXXXX /hdfcergo.bdpg@hdfcbank/UPI/426100000007/Premium",
     "Hdfc Ergo General Insurance Co"),
    ("ACH D- BAJAJ FINANCE LTD-EMI 001", "Bajaj Finance Ltd"),
    ("DEBIT   ACHDr NACH00000000000001 TESTLENDER", "Testlender"),
    ("NACH0000000000000001 CANFIN HOMES LTD DEP TFR", "Canfin Homes Ltd"),
    ("DEP TFR   IMPS/412300000001/TESTONE-XX001-TBNK", "Testone"),
    ("ATM WDL TEST BRANCH 000321", None),  # no counterparty outside the rails
    ("INTEREST CREDIT", None),
])
def test_name(text: str, name: str | None) -> None:
    assert parse(text).name == name


def test_text_is_the_cleaned_narration() -> None:
    assert parse("INT.PD:01-04-2026 TO 30-06-2026").text == "INT PD TO"
    assert parse("DEBIT   ATMCard AMC  123456*7890").text == "DEBIT ATMCARD AMC"
    assert parse("SWEEP TFR DR   00000001 TO 00001 TESTBR").text == "SWEEP TFR DR TO TESTBR"
    assert parse("INR UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER INR").text == "UPI SWIGGY ORDER"
    assert parse("Txn Amt. 1,00,000.00 Charges. .59 /NEFT/ABCD/TESTN0000001 9876543210/Test Person//Fund Transfer"
                 ).text == "NEFT ABCD TEST PERSON FUND TRANSFER"


def test_blank() -> None:
    assert parse("   ") == Narration(None, None, None, None, "")

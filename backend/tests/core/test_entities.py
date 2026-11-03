"""The matcher from a narration to a known business: wildcards before "@", whole-word keywords, aliases. Invented."""

import pytest

from app.entities import ENTITIES_FILE, Entities, Entity, Match, business_key, match_entity, read_entities
from app.narration import parse

SHOP = Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",), ("shop one private limited",))
PAY = Entity("payone", "Pay One", "merchant", ("payone*",), ("payone",), ())
EXAM = Entity("testexam", "Test Exam Board", "exam_body", ("testexam*",), ("testexam",), ())
LIST = Entities((SHOP, PAY, EXAM))


def upi(name: str, vpa: str) -> str:
    return f"UPI-{name}-{vpa}-TEST0000001-612345678901-NOTE"


def key(narration: str, known: Entities = LIST) -> str | None:
    return business_key(parse(narration), known)


def test_two_upi_ids_of_one_business_give_the_same_key() -> None:
    first = key(upi("SHOPONE ORDERS", "shopone.order@testbank"))
    second = key(upi("SHOPONE PAY", "shopone.pay@othertest"))
    third = key(upi("SHOP ONE", "shop.one.refund@testbank"))
    assert first == second == third == "shopone"


@pytest.mark.parametrize("vpa, expected", [
    ("shopone@testbank", "shopone"), ("SHOPONE.X@TESTBANK", "shopone"), ("payone2@testbank", "payone"),
    ("myshopone@testbank", None),  # the pattern holds from the first letter: a wildcard only where written
    ("someone@shopone", None),  # the bank part after "@" is never matched
    ("9000000001@testbank", None),
])
def test_a_pattern_matches_the_whole_part_before_the_at_sign(vpa: str, expected: str | None) -> None:
    assert key(upi("TEST NAME", vpa)) == expected


def test_a_leading_wildcard_matches_any_start() -> None:
    known = Entities((Entity("leading", "Leading", "merchant", ("*tester",)),))
    assert key(upi("X", "my.tester@testbank"), known) == "leading"
    assert key(upi("X", "tester.two@testbank"), known) is None


def test_a_wildcard_in_the_middle_matches_a_run() -> None:
    known = Entities((Entity("middle", "Middle", "merchant", ("shop*pay",)),))
    assert key(upi("X", "shop.one.pay@testbank"), known) == "middle"
    assert key(upi("X", "shop.one.payx@testbank"), known) is None


def test_the_dot_in_a_pattern_is_a_dot_not_any_letter() -> None:
    assert key(upi("X", "shopXone@testbank")) is None


def test_a_keyword_matches_whole_words_of_the_payee_name_only() -> None:
    assert key("UPI-SHOP ONE STORE-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") == "shopone"
    assert key("UPI-THE SHOP ONE LTD-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") == "shopone"
    assert key("UPI-SHOP ONESIE-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") is None
    assert key("UPI-PAYONELY-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") is None


def test_a_keyword_in_the_note_does_not_count() -> None:
    assert key("UPI-TEST PERSON-person@testbank-TEST0000001-612345678901-PAYONE GIFT") is None


def test_an_alias_is_the_whole_name_and_so_is_the_business_name() -> None:
    assert key("UPI-SHOP ONE PRIVATE LIMITED-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") == "shopone"
    assert key("UPI-TEST EXAM BOARD-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") == "testexam"
    assert key("UPI-TEST EXAM BOARD OFFICE-9000000007@TESTBANK-TEST0000001-612345678901-NOTE") is None


def test_a_pattern_beats_an_alias_which_beats_a_keyword_whatever_the_file_order() -> None:
    by_keyword = Entity("first", "First", "merchant", (), ("shared",))
    by_alias = Entity("second", "Second", "merchant", (), (), ("shared name",))
    by_pattern = Entity("third", "Third", "merchant", ("shared*",))
    row = upi("SHARED NAME", "shared.one@testbank")
    assert key(row, Entities((by_keyword, by_alias, by_pattern))) == "third"
    assert key(row, Entities((by_keyword, by_alias))) == "second"
    assert key(row, Entities((by_keyword,))) == "first"


def test_within_a_stage_the_first_business_in_the_file_wins() -> None:
    a = Entity("aaaa", "Aaaa", "merchant", ("shared*",))
    b = Entity("bbbb", "Bbbb", "merchant", ("shared.*",))
    row = upi("X", "shared.one@testbank")
    assert key(row, Entities((a, b))) == "aaaa" and key(row, Entities((b, a))) == "bbbb"


def test_the_match_says_how_and_by_which_term() -> None:
    assert match_entity(parse(upi("X", "shop.one.refund@testbank")), LIST) == Match(SHOP, "vpa_pattern", "shop.one*")
    assert match_entity(parse("UPI-SHOP ONE STORE-9000000007@TESTBANK-TEST0000001-612345678901-N"), LIST) == Match(SHOP, "keyword", "shop one")
    assert match_entity(parse("UPI-SHOP ONE PRIVATE LIMITED-9000000007@TESTBANK-TEST0000001-612345678901-N"), LIST) == Match(SHOP, "alias", "shop one private limited")


@pytest.mark.parametrize("narration", ["ATM WDL TEST BRANCH 000321", "UPI-TEST PERSON-person@testbank-TEST0000001-612345678901-N",
                                       "INTEREST CREDIT"])
def test_a_row_of_no_business_has_no_key(narration: str) -> None:
    assert key(narration) is None


def test_an_empty_list_matches_nothing() -> None:
    assert key(upi("SHOPONE", "shopone@testbank"), Entities(())) is None


@pytest.mark.parametrize("name, expected", [
    ("HDFC ERGO", "hdfc_ergo"), ("HDFC ERGO GENERAL INSURANCE COMPANY", "hdfc_ergo"), ("HDFC ErgoGeneral InsuranceCo", "hdfc_ergo"), ("HDFC ERGO GIC LTD", "hdfc_ergo"),
    ("ICICI LOMBARD", "icici_lombard"), ("ICICI LOMBARD GENERAL INSURANCE", "icici_lombard"),
    ("TATA AIA LIFE INSURANCE COMPANY", "tata_aia"), ("TATA AIALife InsuranceCompan", "tata_aia"),
    ("TATA AIA", "tata_aia"), ("TATA MOTORS", None), ("HDFC BANK", None), ("ICICI BANK", None),
])
def test_the_shipped_list_knows_the_insurers_by_the_name_a_statement_prints(name: str, expected: str | None) -> None:
    known = read_entities(ENTITIES_FILE)
    assert isinstance(known, Entities)
    assert key(f"UPI-{name}-9000000007@TESTBANK-TEST0000001-612345678901-NOTE", known) == expected


@pytest.mark.parametrize("narration", [
    "UPI-APPLE MEDIA SERVICES-APPLESERVICES.BI MANDATE",  # the bank cut the UPI ID short
    "UPI-APPLE MEDIA SERVICES-APPLESERVICES.BECUTION TEST",
    "UPI-APPLE MEDIA SERVICES-APPLESERVICES.BDSI@TESTBANK-TEST0000001-612345678901-NOTE",
    "UPI-AUTOPAY-APPLE MEDIASERVICES-APPLESERVICES.BDSI@TESTBANK-TEST0000001-612345678901-NOTE",
])
def test_the_shipped_list_gives_one_business_to_every_way_a_statement_prints_apple_media_services(
    narration: str,
) -> None:
    known = read_entities(ENTITIES_FILE)
    assert isinstance(known, Entities)
    assert key(narration, known) == "apple_media_services"


def test_the_shipped_list_does_not_take_another_apple_payee_for_it() -> None:
    known = read_entities(ENTITIES_FILE)
    assert isinstance(known, Entities)
    assert key("UPI-APPLE ORCHARD FRUITS-ORCHARD1@TESTBANK-TEST0000001-612345678901-NOTE", known) is None

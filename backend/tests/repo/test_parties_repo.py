"""repo.parties: parties and their aliases."""

import sqlite3

import pytest

from app.repo import parties
from app.repo.parties import AliasConflict, Party
from tests.repo.conftest import count


def test_self_party_exists_once_and_is_stable(db: sqlite3.Connection) -> None:
    first = parties.get_self_party(db)
    assert (first.kind, first.name) == ("self", "Self")
    assert parties.get_self_party(db) == first
    assert count(db, "party") == 1


def test_create_get_rename_round_trip(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "  Test Merchant One ")
    assert p == Party(id=p.id, kind="merchant", name="Test Merchant One")  # name is trimmed
    assert parties.get_party(db, p.id) == p
    renamed = parties.rename_party(db, p.id, "Test Merchant Two")
    assert renamed == Party(id=p.id, kind="merchant", name="Test Merchant Two")
    assert parties.get_party(db, p.id) == renamed


def test_missing_party_is_none(db: sqlite3.Connection) -> None:
    assert parties.get_party(db, 9999) is None
    assert parties.rename_party(db, 9999, "Test Nobody") is None


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_rejected(db: sqlite3.Connection, name: str) -> None:
    with pytest.raises(ValueError, match="name"):
        parties.create_party(db, "person", name)
    p = parties.create_party(db, "person", "Test Person One")
    with pytest.raises(ValueError, match="name"):
        parties.rename_party(db, p.id, name)
    assert parties.get_party(db, p.id) == p


def test_a_second_self_party_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        parties.create_party(db, "self", "Test User Two")
    assert count(db, "party") == 1


def test_unknown_party_kind_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        parties.create_party(db, "company", "Test Company One")


# --- aliases ---

def test_alias_round_trip_and_lookup(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Merchant One")
    a = parties.add_alias(db, p.id, "vpa", "testmerchant1@okbank", "auto")
    assert (a.party_id, a.kind, a.value, a.source) == (p.id, "vpa", "testmerchant1@okbank", "auto")
    assert parties.find_party_by_alias(db, "vpa", "testmerchant1@okbank") == p
    assert parties.list_aliases(db, p.id) == [a]


def test_alias_values_are_normalised_per_kind(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Merchant One")
    assert parties.add_alias(db, p.id, "vpa", "  TestMerchant1@OkBank ", "auto").value == "testmerchant1@okbank"
    assert parties.add_alias(db, p.id, "account_no", " xxxx0002 ", "auto").value == "XXXX0002"
    assert parties.add_alias(db, p.id, "name", "  Test   MERCHANT  One ", "auto").value == "test merchant one"
    assert parties.find_party_by_alias(db, "vpa", "TESTMERCHANT1@okbank") == p
    assert parties.find_party_by_alias(db, "name", "test merchant ONE") == p


def test_adding_the_same_alias_twice_is_a_no_op(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Merchant One")
    first = parties.add_alias(db, p.id, "vpa", "testmerchant1@okbank", "auto")
    again = parties.add_alias(db, p.id, "vpa", "TESTMERCHANT1@okbank", "manual")
    assert again == first  # keeps the original row, source included
    assert count(db, "party_alias") == 1


def test_alias_for_another_party_is_a_conflict(db: sqlite3.Connection) -> None:
    a = parties.create_party(db, "merchant", "Test Merchant One")
    b = parties.create_party(db, "merchant", "Test Merchant Two")
    parties.add_alias(db, a.id, "vpa", "testmerchant1@okbank", "auto")
    with pytest.raises(AliasConflict):
        parties.add_alias(db, b.id, "vpa", "testmerchant1@okbank", "manual")
    assert parties.find_party_by_alias(db, "vpa", "testmerchant1@okbank") == a
    parties.add_alias(db, b.id, "name", "testmerchant1@okbank", "auto")  # boundary: another kind
    assert count(db, "party_alias") == 2


def test_alias_validation(db: sqlite3.Connection) -> None:
    p = parties.create_party(db, "merchant", "Test Merchant One")
    with pytest.raises(ValueError, match="alias"):
        parties.add_alias(db, p.id, "vpa", "   ", "auto")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        parties.add_alias(db, p.id, "email", "x@example.com", "auto")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        parties.add_alias(db, 9999, "vpa", "nobody@okbank", "auto")
    assert count(db, "party_alias") == 0


def test_unknown_alias_is_none_and_listing_is_per_party(db: sqlite3.Connection) -> None:
    a = parties.create_party(db, "person", "Test Person One")
    b = parties.create_party(db, "person", "Test Person Two")
    parties.add_alias(db, a.id, "vpa", "testperson1@okbank", "auto")
    two = parties.add_alias(db, b.id, "vpa", "testperson2@okbank", "manual")
    assert parties.find_party_by_alias(db, "vpa", "nobody@okbank") is None
    assert parties.list_aliases(db, b.id) == [two]
    assert parties.list_aliases(db, 9999) == []

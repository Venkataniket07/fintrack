"""repo.links: the rules the schema cannot check across tables. All data is invented."""

import sqlite3

import pytest

from app.repo import links
from tests.repo.conftest import add_party, count, self_id
from tests.repo.test_clue_owner import alias


def test_a_person_or_the_user_can_own_a_upi_id(db: sqlite3.Connection) -> None:
    person, payee = add_party(db, "Test Person", "person"), add_party(db)
    s = links.create_save(db, "link", person)
    links.set_owner(db, alias(db, payee, "a@testbank"), person, s)
    links.set_owner(db, alias(db, payee, "b@testbank"), self_id(db), links.create_save(db, "mine", self_id(db), payee))
    assert count(db, "clue_owner") == 2


def test_an_account_number_or_a_name_cannot_be_owned(db: sqlite3.Connection) -> None:
    person, payee = add_party(db, "Test Person", "person"), add_party(db)
    s = links.create_save(db, "link", person)
    for kind in ("account_no", "name"):
        with pytest.raises(ValueError):
            links.set_owner(db, alias(db, payee, "xxxxxx1234", kind), person, s)
    assert count(db, "clue_owner") == 0


def test_a_shop_or_a_bank_cannot_own_a_upi_id(db: sqlite3.Connection) -> None:
    payee = add_party(db)
    shop = add_party(db, "Test Shop Two", "merchant")
    s = links.create_save(db, "link", shop)
    with pytest.raises(ValueError):
        links.set_owner(db, alias(db, payee), shop, s)


def test_a_upi_id_has_one_owner_and_a_save_can_drop_its_owners(db: sqlite3.Connection) -> None:
    a, b, payee = add_party(db, "Test Person A", "person"), add_party(db, "Test Person B", "person"), add_party(db)
    al = alias(db, payee)
    s = links.create_save(db, "link", a)
    links.set_owner(db, al, a, s)
    assert links.owner_of(db, al) == a
    with pytest.raises(sqlite3.IntegrityError):
        links.set_owner(db, al, b, links.create_save(db, "link", b))
    assert links.remove_owners(db, s) == 1
    assert links.owner_of(db, al) is None

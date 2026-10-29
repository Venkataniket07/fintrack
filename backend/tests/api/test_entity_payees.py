"""A known business is one payee however many UPI IDs it pays from. Old payees are never merged by this. Invented."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import entities
from app.entities import Entities, Entity
from app.main import app
from app.repo import parties
from app.repo import transactions as repo
from app.repo.transactions import Transaction
from app.services import counterparties
from tests.api.conftest import BASE, PASSWORD
from tests.repo.conftest import add_account, add_party, add_txn, count

SHOP = Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",))
EXAM = Entity("testexam", "Test Exam Board", "exam_body", ("testexam*",))


def upi(name: str, vpa: str, ref: str = "1") -> str:
    return f"UPI-{name}-{vpa}-TEST0000001-61234567890{ref}-NOTE"


@pytest.fixture(autouse=True)
def known(monkeypatch: pytest.MonkeyPatch) -> Entities:
    got = Entities((SHOP, EXAM))
    monkeypatch.setattr(entities, "_active", got)
    monkeypatch.setattr(entities, "_problem", None)
    return got


def add_rows(db: sqlite3.Connection, *narrations: str) -> list[int]:
    acc = add_account(db)
    return [add_txn(db, acc, "debit", 1000 + i, "2026-03-10", narration=n, balance=50_000 + i)
            for i, n in enumerate(narrations)]


def payee(db: sqlite3.Connection, txn: int) -> int | None:
    return db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (txn,)).fetchone()[0]


def unresolved(db: sqlite3.Connection, txn: int) -> Transaction:
    return next(r for r in repo.rows_without_party(db) if r.id == txn)


def keyed(db: sqlite3.Connection) -> int:
    return db.execute("SELECT count(*) FROM party WHERE entity_key IS NOT NULL").fetchone()[0]


def test_two_imports_under_different_upi_ids_give_one_payee(db: sqlite3.Connection) -> None:
    a, b = add_rows(db, upi("SHOPONE ORDERS", "shopone.order@testbank"), upi("SHOP ONE PAY", "shop.one.pay@othertest", "2"))
    counterparties.resolve_rows(db, [unresolved(db, a)])  # the first import
    counterparties.resolve_rows(db, [unresolved(db, b)])  # a later one
    assert payee(db, a) is not None and payee(db, a) == payee(db, b)
    p = parties.get_party(db, payee(db, a) or 0)
    assert p is not None and (p.kind, p.name) == ("merchant", "Shop One")
    assert db.execute("SELECT entity_key FROM party WHERE id = ?", (p.id,)).fetchone()[0] == "shopone"
    assert count(db, "party") == 2  # the user and the business


def test_both_upi_ids_belong_to_the_business_afterwards(db: sqlite3.Connection) -> None:
    a, b = add_rows(db, upi("SHOPONE ORDERS", "shopone.order@testbank"), upi("X", "shop.one.pay@othertest", "2"))
    counterparties.backfill(db)
    p = payee(db, a)
    assert p is not None and p == payee(db, b)
    vpas = {al.value for al in parties.list_aliases(db, p) if al.kind == "vpa"}
    assert vpas == {"shopone.order@testbank", "shop.one.pay@othertest"}


def test_the_count_says_one_party_was_made(db: sqlite3.Connection) -> None:
    add_rows(db, upi("A", "shopone.a@testbank"), upi("B", "shopone.b@testbank", "2"), upi("C", "shop.one.c@testbank", "3"))
    got = counterparties.backfill(db)
    assert (got.rows, got.created) == (3, 1)


def test_a_business_that_is_an_exam_body_is_an_institution(db: sqlite3.Connection) -> None:
    (a,) = add_rows(db, upi("TEST EXAM BOARD", "testexam.fees@testbank"))
    counterparties.backfill(db)
    p = parties.get_party(db, payee(db, a) or 0)
    assert p is not None and p.kind == "institution"


def test_a_row_of_no_business_resolves_as_before(db: sqlite3.Connection) -> None:
    a, b = add_rows(db, upi("TEST PERSON ONE", "person.one@testbank"), upi("TEST PERSON TWO", "person.two@testbank", "2"))
    counterparties.backfill(db)
    assert payee(db, a) != payee(db, b) and keyed(db) == 0


def test_a_payee_that_already_owns_the_upi_id_keeps_it_and_nothing_is_merged(db: sqlite3.Connection) -> None:
    old = add_party(db, "Shop One Orders")
    db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', 'shopone.order@testbank', 'auto')", (old,))
    a, b = add_rows(db, upi("SHOPONE ORDERS", "shopone.order@testbank"), upi("SHOP ONE PAY", "shop.one.pay@othertest", "2"))
    counterparties.backfill(db)
    assert payee(db, a) == old  # its own UPI ID, as before
    assert payee(db, b) not in (None, old)  # the new one goes to the business
    assert count(db, "party") == 3  # the user, the old payee and the business: none merged


def test_a_payee_you_set_by_hand_is_left_alone(db: sqlite3.Connection) -> None:
    mine = add_party(db, "Test Payee Mine")
    (a,) = add_rows(db, upi("SHOPONE", "shopone.order@testbank"))
    db.execute('UPDATE "transaction" SET party_id = ?, party_source = ? WHERE id = ?', (mine, "manual", a))
    counterparties.backfill(db)
    assert payee(db, a) == mine and keyed(db) == 0


def test_a_renamed_business_payee_is_still_the_business(db: sqlite3.Connection) -> None:
    (a,) = add_rows(db, upi("SHOPONE", "shopone.order@testbank"))
    counterparties.backfill(db)
    parties.rename_party(db, payee(db, a) or 0, "My Corner Shop")
    (b,) = add_rows(db, upi("SHOP ONE", "shop.one.new@testbank", "2"))
    counterparties.backfill(db)
    assert payee(db, b) == payee(db, a)


def test_a_second_run_changes_nothing(db: sqlite3.Connection) -> None:
    add_rows(db, upi("A", "shopone.a@testbank"), upi("B", "shop.one.b@testbank", "2"))
    counterparties.backfill(db)
    assert counterparties.backfill(db) == counterparties.Resolved(0, 0)


def test_a_broken_entities_file_still_lets_an_import_commit(
        db: sqlite3.Connection, fx: dict[str, bytes], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = tmp_path / "entities.yaml"
    bad.write_text("entities:\n  - {key: shopone, name: Shop One, type: merchant, vpa_patterns: [abc*]}\n", encoding="utf-8")
    monkeypatch.setattr(entities, "ENTITIES_FILE", bad)
    monkeypatch.setattr(entities, "_active", None)
    monkeypatch.setattr(entities, "_problem", None)
    acc = add_account(db)
    with TestClient(app, base_url=BASE) as c:
        assert c.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 200
        token = c.post("/api/imports/preview", files={"file": ("hdfc_statement.xlsx", fx["hdfc_statement.xlsx"])}).json()["token"]
        r = c.post("/api/imports/commit", json={"token": token, "account_id": acc})
        assert r.status_code == 200, r.text
    assert db.execute('SELECT count(*) FROM "transaction" WHERE party_id IS NOT NULL').fetchone()[0] > 0
    assert keyed(db) == 0 and entities.entities_problem() is not None

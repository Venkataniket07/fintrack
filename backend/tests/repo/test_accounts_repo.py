"""repo.accounts: accounts and balance snapshots."""

import re
import sqlite3

import pytest

from app.repo import accounts, parties
from app.repo.accounts import Account
from tests.repo.conftest import add_import, count


def make(db: sqlite3.Connection, kind: str = "savings", name: str = "Test Savings", bank: str | None = None,
         account_no_masked: str | None = None, parent_account_id: int | None = None) -> Account:
    owner = parties.get_self_party(db).id
    return accounts.create_account(db, owner, kind, name, bank, account_no_masked, parent_account_id)


def test_create_get_round_trip(db: sqlite3.Connection) -> None:
    a = make(db, bank="hdfc", account_no_masked="XXXXXXXXXX0001")
    assert a == Account(id=a.id, owner_party_id=parties.get_self_party(db).id, kind="savings", bank="hdfc",
                        name="Test Savings", account_no_masked="XXXXXXXXXX0001", parent_account_id=None)
    assert accounts.get_account(db, a.id) == a
    assert accounts.get_account(db, 9999) is None


def test_cash_account_needs_no_bank(db: sqlite3.Connection) -> None:
    c = make(db, "cash", "Test Wallet")
    assert (c.bank, c.account_no_masked) == (None, None)


def test_list_is_in_creation_order(db: sqlite3.Connection) -> None:
    assert accounts.list_accounts(db) == []
    a, b = make(db, name="Test Savings One"), make(db, "current", "Test Current One")
    assert accounts.list_accounts(db) == [a, b]


def test_rename(db: sqlite3.Connection) -> None:
    a = make(db)
    renamed = accounts.rename_account(db, a.id, " Test Savings Two ")
    assert renamed is not None and renamed.name == "Test Savings Two"
    assert accounts.get_account(db, a.id) == renamed
    assert accounts.rename_account(db, 9999, "Test Nobody") is None
    with pytest.raises(ValueError, match="name"):
        accounts.rename_account(db, a.id, "  ")
    with pytest.raises(ValueError, match="name"):
        make(db, name="")


def test_mod_deposit_points_at_its_savings_account(db: sqlite3.Connection) -> None:
    sav = make(db, bank="sbi")
    mod = make(db, "deposit", "Test SBI MOD", bank="sbi", parent_account_id=sav.id)
    assert accounts.get_account(db, mod.id) == mod and mod.parent_account_id == sav.id
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        make(db, "deposit", "Test Orphan MOD", parent_account_id=9999)


def test_unknown_kind_and_owner_are_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        make(db, "fd")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        accounts.create_account(db, 9999, "savings", "Test Savings")
    assert count(db, "account") == 0


# --- snapshots ---

def test_snapshot_round_trip_and_timestamp(db: sqlite3.Connection) -> None:
    a = make(db, "deposit", "Test SBI MOD")
    assert accounts.add_snapshot(db, a.id, "2026-03-31", 2500000, "manual") is True
    s = accounts.latest_snapshot(db, a.id)
    assert s is not None
    assert (s.account_id, s.import_id, s.snapshot_date, s.balance_paise, s.source) == (
        a.id, None, "2026-03-31", 2500000, "manual")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d.*\+00:00", s.created_at)  # ISO 8601 UTC


def test_latest_snapshot_is_the_newest_date(db: sqlite3.Connection) -> None:
    a = make(db)
    accounts.add_snapshot(db, a.id, "2026-04-30", 200, "manual")
    accounts.add_snapshot(db, a.id, "2026-03-31", 100, "manual")
    s = accounts.latest_snapshot(db, a.id)
    assert s is not None and (s.snapshot_date, s.balance_paise) == ("2026-04-30", 200)
    assert accounts.latest_snapshot(db, make(db, name="Test Savings Two").id) is None
    assert accounts.latest_snapshot(db, 9999) is None


def test_same_date_prefers_the_statement_over_a_manual_entry(db: sqlite3.Connection) -> None:
    a = make(db)
    imp = add_import(db, a.id)
    accounts.add_snapshot(db, a.id, "2026-03-31", 100, "manual")
    accounts.add_snapshot(db, a.id, "2026-03-31", 150, "statement_footer", imp)
    s = accounts.latest_snapshot(db, a.id)
    assert s is not None and (s.source, s.balance_paise, s.import_id) == ("statement_footer", 150, imp)


def test_reimport_does_not_stack_snapshots(db: sqlite3.Connection) -> None:
    a = make(db)
    imp = add_import(db, a.id)
    assert accounts.add_snapshot(db, a.id, "2026-03-31", 100, "statement_header", imp) is True
    assert accounts.add_snapshot(db, a.id, "2026-03-31", 100, "statement_header", imp) is False
    assert accounts.add_snapshot(db, a.id, "2026-03-31", 100, "statement_footer", imp) is True  # boundary: source
    assert count(db, "account_snapshot") == 2


def test_negative_and_zero_balances_are_kept(db: sqlite3.Connection) -> None:
    card = make(db, "credit_card", "Test Card")
    accounts.add_snapshot(db, card.id, "2026-03-31", -150000, "manual")
    accounts.add_snapshot(db, card.id, "2026-04-30", 0, "manual")
    s = accounts.latest_snapshot(db, card.id)
    assert s is not None and s.balance_paise == 0
    assert accounts.latest_snapshot(db, make(db, name="Test Savings Two").id) is None


@pytest.mark.parametrize("balance", [12.5, "12.5", True])
def test_balance_must_be_integer_paise(db: sqlite3.Connection, balance: object) -> None:
    a = make(db)
    with pytest.raises(TypeError, match="paise"):
        accounts.add_snapshot(db, a.id, "2026-03-31", balance, "manual")  # pyright: ignore[reportArgumentType]
    assert count(db, "account_snapshot") == 0


def test_snapshot_source_and_import_must_agree(db: sqlite3.Connection) -> None:
    a = make(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        accounts.add_snapshot(db, a.id, "2026-03-31", 100, "statement_header")  # no import
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        accounts.add_snapshot(db, a.id, "2026-03-31", 100, "manual", add_import(db, a.id))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        accounts.add_snapshot(db, 9999, "2026-03-31", 100, "manual")
    assert count(db, "account_snapshot") == 0

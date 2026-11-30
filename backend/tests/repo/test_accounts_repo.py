"""repo.accounts: accounts and balance snapshots."""

import re
import sqlite3

import pytest

from app.repo import accounts, parties, transactions
from app.repo.db import transaction
from app.repo.accounts import Account
from tests.repo.conftest import add_import, add_txn, count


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


def test_update_replaces_name_number_and_parent(db: sqlite3.Connection) -> None:
    sav = make(db, bank="sbi")
    mod = make(db, "deposit", "Test SBI MOD", bank="sbi")
    updated = accounts.update_account(db, mod.id, " Test SBI MOD Two ", "XXXX0002", sav.id)
    assert updated is not None
    assert (updated.name, updated.account_no_masked, updated.parent_account_id) == ("Test SBI MOD Two", "XXXX0002", sav.id)
    assert (updated.kind, updated.bank) == ("deposit", "sbi")  # what the account is stays fixed
    assert accounts.get_account(db, mod.id) == updated
    cleared = accounts.update_account(db, mod.id, "Test SBI MOD Two", None, None)
    assert cleared is not None and (cleared.account_no_masked, cleared.parent_account_id) == (None, None)
    assert accounts.update_account(db, 9999, "Test Nobody", None, None) is None
    with pytest.raises(ValueError, match="name"):
        accounts.update_account(db, mod.id, "  ", None, None)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        accounts.update_account(db, mod.id, "Test SBI MOD Two", None, mod.id)


def test_unknown_kind_and_owner_are_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        make(db, "fd")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        accounts.create_account(db, 9999, "savings", "Test Savings")
    assert count(db, "account") == 0


def holder(db: sqlite3.Connection, account_id: int) -> tuple[str | None, str | None]:
    a = accounts.get_account(db, account_id)
    assert a is not None
    return a.holder_name, a.holder_name_status


def own_alias(db: sqlite3.Connection, name: str) -> parties.Party | None:
    return parties.find_party_by_alias(db, "name", name)


def test_new_account_has_no_holder_name(db: sqlite3.Connection) -> None:
    assert holder(db, make(db).id) == (None, None)


def test_suggest_sets_only_the_first_name(db: sqlite3.Connection) -> None:
    a = make(db)
    assert accounts.suggest_holder_name(db, a.id, "  Test   User One ") is True
    assert holder(db, a.id) == ("Test User One", "suggested")  # whitespace tidied, case kept for display
    assert accounts.suggest_holder_name(db, a.id, "Test User Two") is False  # only the first import offers a name
    assert holder(db, a.id) == ("Test User One", "suggested")
    assert accounts.suggest_holder_name(db, 9999, "Test User One") is False
    with pytest.raises(ValueError, match="name"):
        accounts.suggest_holder_name(db, make(db, name="Test Savings Two").id, "  ")
    assert own_alias(db, "Test User One") is None  # a suggestion is not an alias


def test_confirm_saves_a_name_alias_on_the_self_party(db: sqlite3.Connection) -> None:
    a = make(db)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    confirmed = accounts.confirm_holder_name(db, a.id)
    assert confirmed is not None and confirmed.holder_name_status == "confirmed"
    assert own_alias(db, "TEST USER ONE") == parties.get_self_party(db)  # normalised
    alias = parties.list_aliases(db, parties.get_self_party(db).id)[0]
    assert (alias.kind, alias.value, alias.source) == ("name", "test user one", "manual")  # the user decided


def test_confirm_twice_or_without_a_suggestion_is_refused(db: sqlite3.Connection) -> None:
    a = make(db)
    with pytest.raises(accounts.NoSuggestion):
        accounts.confirm_holder_name(db, a.id)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    accounts.confirm_holder_name(db, a.id)
    with pytest.raises(accounts.NoSuggestion):
        accounts.confirm_holder_name(db, a.id)
    with pytest.raises(accounts.NoSuggestion):
        accounts.reject_holder_name(db, a.id)  # a confirmed name is not rejected here
    assert accounts.confirm_holder_name(db, 9999) is None
    assert accounts.reject_holder_name(db, 9999) is None


def test_reject_is_remembered_and_saves_no_alias(db: sqlite3.Connection) -> None:
    a = make(db)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    rejected = accounts.reject_holder_name(db, a.id)
    assert rejected is not None and rejected.holder_name_status == "rejected"
    assert own_alias(db, "Test User One") is None
    assert accounts.suggest_holder_name(db, a.id, "Test User One") is False  # not offered again
    with pytest.raises(accounts.NoSuggestion):
        accounts.confirm_holder_name(db, a.id)


@pytest.mark.parametrize("has_other_alias", [False, True])
def test_confirm_claims_an_auto_alias_and_its_payee_rows(db: sqlite3.Connection, has_other_alias: bool) -> None:
    old = parties.create_party(db, "merchant", "Test User One")
    alias = parties.add_alias(db, old.id, "name", "test user one", "auto")
    handle = parties.add_alias(db, old.id, "vpa", "test@bank", "auto") if has_other_alias else None
    a, b = make(db), make(db, name="Test Savings Two")
    txn_ids = [add_txn(db, account.id) for account in (a, b)]
    for txn_id in txn_ids:
        assert transactions.set_auto_party(db, txn_id, old.id)
    accounts.suggest_holder_name(db, a.id, "Test User One")

    confirmed = accounts.confirm_holder_name(db, a.id)

    assert confirmed is not None and confirmed.holder_name_status == "confirmed"
    self_id = parties.get_self_party(db).id
    assert parties.find_alias(db, "name", "TEST USER ONE") == parties.Alias(
        alias.id, self_id, "name", "test user one", "manual")
    rows = transactions.get_transactions(db, txn_ids)
    assert set(rows) == set(txn_ids)
    assert all((row.party_id, row.party_source) == (self_id, "auto") for row in rows.values())
    if handle is not None:
        assert parties.get_party(db, old.id) == old
        assert parties.list_aliases(db, old.id) == [handle]
    else:
        assert parties.get_party(db, old.id) is None


def test_confirm_preserves_a_party_linked_as_a_person(db: sqlite3.Connection) -> None:
    old = parties.create_party(db, "person", "Test User One")
    parties.add_alias(db, old.id, "name", "test user one", "auto")
    a = make(db)
    txn_id = add_txn(db, a.id)
    assert transactions.set_auto_party(db, txn_id, old.id)
    transactions.set_linked_person(db, txn_id, old.id)
    accounts.suggest_holder_name(db, a.id, "Test User One")

    accounts.confirm_holder_name(db, a.id)

    row = transactions.get_transaction(db, txn_id)
    assert row is not None and (row.party_id, row.person_id) == (parties.get_self_party(db).id, old.id)
    assert parties.get_party(db, old.id) == old


def test_confirm_that_hits_a_manual_alias_conflict_changes_nothing(db: sqlite3.Connection) -> None:
    other = parties.create_party(db, "person", "Test Person Two")
    parties.add_alias(db, other.id, "name", "test user one", "manual")
    a = make(db)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    with pytest.raises(parties.AliasConflict):
        accounts.confirm_holder_name(db, a.id)
    assert holder(db, a.id) == ("Test User One", "suggested")  # still open: the user can reject it
    assert own_alias(db, "Test User One") == other


def test_confirm_makes_an_existing_self_alias_manual(db: sqlite3.Connection) -> None:
    self_id = parties.get_self_party(db).id
    alias = parties.add_alias(db, self_id, "name", "Test User One", "auto")
    a = make(db)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    accounts.confirm_holder_name(db, a.id)
    assert parties.list_aliases(db, self_id) == [parties.Alias(alias.id, self_id, alias.kind, alias.value, "manual")]


def test_second_account_with_the_same_name_confirms_to_the_same_alias(db: sqlite3.Connection) -> None:
    a, b = make(db), make(db, name="Test Savings Two")
    for acc in (a, b):
        accounts.suggest_holder_name(db, acc.id, "Test User One")
        accounts.confirm_holder_name(db, acc.id)
    assert len(parties.list_aliases(db, parties.get_self_party(db).id)) == 1


def test_confirm_inside_an_open_transaction_follows_it(db: sqlite3.Connection) -> None:
    a = make(db)
    accounts.suggest_holder_name(db, a.id, "Test User One")
    with pytest.raises(RuntimeError):
        with transaction(db):
            accounts.confirm_holder_name(db, a.id)
            raise RuntimeError
    assert holder(db, a.id) == ("Test User One", "suggested")
    assert own_alias(db, "Test User One") is None
    with transaction(db):
        accounts.confirm_holder_name(db, a.id)
    assert holder(db, a.id) == ("Test User One", "confirmed")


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


def test_a_missing_account_number_is_filled_in(db: sqlite3.Connection) -> None:
    a = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Test", "HDFC").id
    assert accounts.set_number_if_missing(db, a, "XXXXXXXXXX0001") is True
    found = accounts.get_account(db, a)
    assert found is not None and found.account_no_masked == "XXXXXXXXXX0001"


def test_an_existing_account_number_is_never_replaced(db: sqlite3.Connection) -> None:
    a = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Test", "HDFC", "XXXXXXXXXX0001").id
    assert accounts.set_number_if_missing(db, a, "XXXXXXXXXX0002") is False
    found = accounts.get_account(db, a)
    assert found is not None and found.account_no_masked == "XXXXXXXXXX0001"


def test_filling_in_a_number_for_a_missing_account_does_nothing(db: sqlite3.Connection) -> None:
    assert accounts.set_number_if_missing(db, 999, "XXXXXXXXXX0001") is False

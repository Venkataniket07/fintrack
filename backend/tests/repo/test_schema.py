"""schema.sql: structure, portability, parties, aliases, accounts and balance snapshots."""

import re
import sqlite3

import pytest

from app.repo.db import latest_version
from tests.repo.conftest import NOW, SCHEMA, add_account, add_import, add_party, apply_schema, count, self_id

TABLES = {"party", "party_alias", "account", "import", "transaction", "import_transaction", "transfer_link",
          "recurring_series", "recurring_series_txn", "account_snapshot", "review_label", "app_auth", "session", "app_setting",
          "link_save", "clue_owner", "link_save_row", "clue_owner_prev", "party_merge", "party_merge_item", "party_apart",
          "transfer_check", "ruleset", "ruleset_category", "ruleset_rule", "rule_run", "rule_run_change", "job", "job_event", "schedule"}


def tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r[0] for r in rows}


def columns(conn: sqlite3.Connection, table: str) -> list[tuple[str, str]]:
    """(name, declared type) of each column."""
    return [(r[1], r[2]) for r in conn.execute(f'PRAGMA table_info("{table}")')]


def test_all_tables_exist_and_every_migration_is_applied(db: sqlite3.Connection) -> None:
    assert tables(db) == TABLES | {"transaction_search", "transaction_search_data", "transaction_search_idx",
                                  "transaction_search_docsize", "transaction_search_config"}
    assert db.execute("PRAGMA user_version").fetchone()[0] == latest_version()


def test_columns_are_only_integer_or_text(db: sqlite3.Connection) -> None:
    bad = [(t, c, ty) for t in TABLES for c, ty in columns(db, t) if ty not in ("INTEGER", "TEXT")]
    assert bad == []


def test_no_password_column_anywhere(db: sqlite3.Connection) -> None:
    names = [c for t in TABLES for c, _ in columns(db, t)]
    assert not [n for n in names if re.search(r"pass(word)?|pwd|secret", n, re.I)]


def test_schema_text_avoids_non_portable_constructs() -> None:
    sql = re.sub(r"--[^\n]*", "", SCHEMA.read_text(encoding="utf-8")).upper()  # comments may name them
    for word in ("INSERT OR IGNORE", "INSERT OR REPLACE", "AUTOINCREMENT", "WITHOUT ROWID", "STRICT", "GLOB",
                 "REAL", "FLOAT", "DOUBLE", "NUMERIC", "DECIMAL", "DATETIME", "TIMESTAMP", "BOOLEAN", "BLOB"):
        assert not re.search(rf"\b{word}\b", sql), word
    # typeof() is the one accepted SQLite-only construct; it must only appear as an integer guard
    assert set(re.findall(r"TYPEOF\([A-Z_]+\) = '([A-Z]+)'", sql)) == {"INTEGER"}


def test_foreign_keys_are_enforced(db: sqlite3.Connection) -> None:
    assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_schema_applied_twice_is_harmless(db: sqlite3.Connection) -> None:
    add_account(db)
    apply_schema(db)  # IF NOT EXISTS everywhere; the seed is ON CONFLICT DO NOTHING
    assert count(db, "party") == 1
    assert count(db, "account") == 1
    assert db.execute("PRAGMA user_version").fetchone()[0] == 1


def test_exactly_one_self_party_is_seeded(db: sqlite3.Connection) -> None:
    assert db.execute("SELECT kind, name FROM party").fetchall() == [("self", "Self")]


def test_second_self_party_rejected(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_party(db, "Test User One", "self")
    add_party(db, "Test User Two", "person")  # boundary: other kinds are unlimited
    add_party(db, "Test User Three", "person")


def test_seed_statement_is_idempotent(db: sqlite3.Connection) -> None:
    db.execute("INSERT INTO party (kind, name) VALUES ('self', 'Self') ON CONFLICT DO NOTHING")
    assert count(db, "party") == 1


@pytest.mark.parametrize("kind", ["company", "", None])
def test_party_kind_checked(db: sqlite3.Connection, kind: str | None) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO party (kind, name) VALUES (?, 'Test Bank One')", (kind,))


def test_party_with_an_account_cannot_be_deleted(db: sqlite3.Connection) -> None:
    add_account(db)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM party WHERE id = ?", (self_id(db),))


def add_alias(conn: sqlite3.Connection, party: int, kind: str, value: str) -> None:
    conn.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, 'auto')",
                 (party, kind, value))


def test_one_vpa_points_at_one_party(db: sqlite3.Connection) -> None:
    a, b = add_party(db, "Test Merchant One"), add_party(db, "Test Merchant Two")
    add_alias(db, a, "vpa", "testmerchant1@okbank")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_alias(db, b, "vpa", "testmerchant1@okbank")
    add_alias(db, b, "name", "testmerchant1@okbank")  # boundary: same text under another kind
    add_alias(db, a, "vpa", "testmerchant1@okhdfc")  # a party may have several VPAs


def test_alias_kind_and_orphan_rejected(db: sqlite3.Connection) -> None:
    p = add_party(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_alias(db, p, "email", "x@example.com")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_alias(db, 9999, "vpa", "nobody@okbank")


def test_aliases_go_with_their_party(db: sqlite3.Connection) -> None:
    p = add_party(db)
    add_alias(db, p, "account_no", "XXXXXXXX0002")
    db.execute("DELETE FROM party WHERE id = ?", (p,))
    assert count(db, "party_alias") == 0


@pytest.mark.parametrize("kind", ["savings", "current", "deposit", "cash", "credit_card"])
def test_account_kinds_accepted(db: sqlite3.Connection, kind: str) -> None:
    add_account(db, kind)


@pytest.mark.parametrize("kind", ["fd", "Savings", "", None])
def test_account_kind_rejected(db: sqlite3.Connection, kind: str | None) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_account(db, kind)


def test_account_has_no_stored_balance(db: sqlite3.Connection) -> None:
    assert not [c for c, _ in columns(db, "account") if "balance" in c]


def test_mod_deposit_points_at_its_savings_account(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM account WHERE id = ?", (sav,))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("UPDATE account SET parent_account_id = id WHERE id = ?", (mod,))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_account(db, "deposit", parent=9999)


@pytest.mark.parametrize("status", ["suggested", "confirmed", "rejected"])
def test_holder_name_status_accepted(db: sqlite3.Connection, status: str) -> None:
    a = add_account(db)
    db.execute("UPDATE account SET holder_name = 'Test User One', holder_name_status = ? WHERE id = ?", (status, a))


@pytest.mark.parametrize("status", ["pending", "", "CONFIRMED"])
def test_holder_name_status_rejected(db: sqlite3.Connection, status: str) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("UPDATE account SET holder_name = 'Test User One', holder_name_status = ? WHERE id = ?", (status, a))


def test_holder_name_and_status_go_together(db: sqlite3.Connection) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):  # a name with no decision state
        db.execute("UPDATE account SET holder_name = 'Test User One' WHERE id = ?", (a,))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):  # a state with no name
        db.execute("UPDATE account SET holder_name_status = 'suggested' WHERE id = ?", (a,))
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):  # a blank name
        db.execute("UPDATE account SET holder_name = '  ', holder_name_status = 'suggested' WHERE id = ?", (a,))


def add_snapshot(conn: sqlite3.Connection, account: int, balance: object, date: str = "2026-03-31",
                 source: str = "statement_header", imp: int | None = None) -> None:
    conn.execute(
        "INSERT INTO account_snapshot (account_id, import_id, snapshot_date, balance_paise, source, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)", (account, imp, date, balance, source, NOW))


def test_mod_balance_is_a_snapshot_and_unique_per_date_and_source(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", bank="sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    imp = add_import(db, sav)
    add_snapshot(db, mod, 2500000, imp=imp)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_snapshot(db, mod, 2500000, imp=imp)  # a re-import does not stack
    add_snapshot(db, mod, 2600000, date="2026-04-30", imp=imp)  # boundary: another date
    add_snapshot(db, mod, 2600000, date="2026-04-30", source="manual")  # boundary: another source
    db.execute("INSERT INTO account_snapshot (account_id, import_id, snapshot_date, balance_paise, source, created_at)"
               " VALUES (?, ?, '2026-03-31', 1, 'statement_header', ?) ON CONFLICT DO NOTHING", (mod, imp, NOW))
    assert count(db, "account_snapshot") == 3


@pytest.mark.parametrize("balance", [12.5, "12.5", None])
def test_snapshot_balance_is_integer_paise(db: sqlite3.Connection, balance: object) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError):
        add_snapshot(db, a, balance, source="manual")


def test_snapshot_accepts_negative_and_zero(db: sqlite3.Connection) -> None:
    a = add_account(db, "credit_card")
    add_snapshot(db, a, -150000, source="manual")
    add_snapshot(db, a, 0, date="2026-04-30", source="manual")


def test_snapshot_source_and_import_must_agree(db: sqlite3.Connection) -> None:
    a = add_account(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_snapshot(db, a, 100, source="statement_header")  # from a statement but no import
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_snapshot(db, a, 100, source="computed", imp=add_import(db, a))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_snapshot(db, 9999, 100, source="manual")


def test_snapshot_has_no_link_to_transactions(db: sqlite3.Connection) -> None:
    targets = {r[2] for r in db.execute("PRAGMA foreign_key_list(account_snapshot)")}
    assert targets == {"account", "import"}


def add_auth(conn: sqlite3.Connection, row_id: int = 1, failed: object = 0) -> None:
    conn.execute(
        "INSERT INTO app_auth (id, scrypt_hash, salt, scrypt_n, scrypt_r, scrypt_p, failed_count, created_at,"
        " changed_at) VALUES (?, ?, ?, 16384, 8, 1, ?, ?, ?)", (row_id, "a" * 64, "b" * 32, failed, NOW, NOW))


def add_session(conn: sqlite3.Connection, token_hash: str = "c" * 64) -> None:
    conn.execute("INSERT INTO session (token_hash, created_at, last_seen_at, expires_at) VALUES (?, ?, ?, ?)",
                 (token_hash, NOW, NOW, NOW))


def test_there_is_one_app_password_row(db: sqlite3.Connection) -> None:
    add_auth(db)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_auth(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_auth(db, row_id=2)


@pytest.mark.parametrize("failed", [-1, 1.5, "one"])
def test_failed_count_is_a_count(db: sqlite3.Connection, failed: object) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_auth(db, failed=failed)


def set_recovery(conn: sqlite3.Connection, **over: object) -> None:
    values: dict[str, object] = {"recovery_hash": "d" * 64, "recovery_salt": "e" * 32, "recovery_scrypt_n": 16384,
                                 "recovery_scrypt_r": 8, "recovery_scrypt_p": 1, "recovery_created_at": NOW}
    values.update(over)
    conn.execute(f"UPDATE app_auth SET {', '.join(f'{k} = ?' for k in values)} WHERE id = 1", tuple(values.values()))


def test_the_recovery_code_is_off_until_turned_on_and_can_be_turned_off(db: sqlite3.Connection) -> None:
    add_auth(db)
    assert db.execute("SELECT recovery_hash, recovery_created_at FROM app_auth").fetchone() == (None, None)
    set_recovery(db)
    assert db.execute("SELECT recovery_hash FROM app_auth").fetchone() == ("d" * 64,)
    set_recovery(db, recovery_hash=None, recovery_salt=None, recovery_scrypt_n=None, recovery_scrypt_r=None,
                 recovery_scrypt_p=None, recovery_created_at=None)
    assert db.execute("SELECT recovery_hash FROM app_auth").fetchone() == (None,)


@pytest.mark.parametrize("field", ["recovery_hash", "recovery_salt", "recovery_scrypt_n", "recovery_scrypt_r",
                                   "recovery_scrypt_p", "recovery_created_at"])
def test_a_recovery_code_is_all_stored_or_not_at_all(db: sqlite3.Connection, field: str) -> None:
    add_auth(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        set_recovery(db, **{field: None})


@pytest.mark.parametrize("over", [{"recovery_hash": "d" * 63}, {"recovery_salt": "e" * 31},
                                  {"recovery_scrypt_n": 1}, {"recovery_scrypt_n": "big"}, {"recovery_scrypt_r": 0},
                                  {"recovery_scrypt_p": 0}, {"recovery_created_at": "yesterday"}])
def test_a_recovery_code_has_a_full_hash_a_full_salt_and_real_costs(db: sqlite3.Connection,
                                                                    over: dict[str, object]) -> None:
    add_auth(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        set_recovery(db, **over)


def test_session_token_hash_is_unique_and_full_length(db: sqlite3.Connection) -> None:
    add_session(db)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_session(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_session(db, "plain-token")

"""schema.sql: transfer links (two-sided, one-sided SBI sweep) and recurring series."""

import sqlite3

import pytest

from tests.repo.conftest import NOW, add_account, add_link, add_party, add_txn, count, insert


def two_accounts(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


# --- two-sided links ---

def test_two_sided_link_accepted(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    d, c = add_txn(db, sav, "debit", 50000), add_txn(db, cur, "credit", 50000, "2026-01-08")  # 3 days apart
    add_link(db, sav, cur, 50000, d, c)


def test_legs_must_have_the_right_direction(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    d1, d2 = add_txn(db, sav, "debit", 50000), add_txn(db, cur, "debit", 50000)
    c1 = add_txn(db, cur, "credit", 50000)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, sav, cur, 50000, d1, d2)  # credit leg is a debit row
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, cur, sav, 50000, c1, None)  # debit leg is a credit row
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("INSERT INTO transfer_link (amount_paise, debit_account_id, debit_txn_id, debit_direction,"
                   " credit_account_id, credit_txn_id, status, source, created_at)"
                   " VALUES (50000, ?, ?, 'credit', ?, NULL, 'suggested', 'manual', ?)", (cur, c1, sav, NOW))


def test_leg_account_must_be_the_rows_account(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    third = add_account(db, "savings", "Test Savings Two", "sbi")
    d, c = add_txn(db, sav, "debit", 50000), add_txn(db, cur, "credit", 50000)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, third, cur, 50000, d, c)


def test_legs_must_be_in_different_accounts(db: sqlite3.Connection) -> None:
    sav = add_account(db)
    d, c = add_txn(db, sav, "debit", 50000), add_txn(db, sav, "credit", 50000, "2026-01-06")
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_link(db, sav, sav, 50000, d, c)


def test_same_row_cannot_be_both_legs(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    d = add_txn(db, sav, "debit", 50000)
    with pytest.raises(sqlite3.IntegrityError):
        add_link(db, sav, cur, 50000, d, d)


@pytest.mark.parametrize("link_amount", [49900, 50100])
def test_amounts_must_match(db: sqlite3.Connection, link_amount: int) -> None:
    sav, cur = two_accounts(db)
    d, c = add_txn(db, sav, "debit", 50000), add_txn(db, cur, "credit", 49900)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, sav, cur, link_amount, d, c)


def test_link_needs_at_least_one_row(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_link(db, sav, cur, 50000)


@pytest.mark.parametrize(("status", "decided"), [("suggested", NOW), ("confirmed", None), ("rejected", None),
                                                 ("auto", NOW)])
def test_decision_time_matches_status(db: sqlite3.Connection, status: str, decided: str | None) -> None:
    sav, cur = two_accounts(db)
    d = add_txn(db, sav, "debit", 50000)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("INSERT INTO transfer_link (amount_paise, debit_account_id, debit_txn_id, credit_account_id,"
                   " status, source, created_at, decided_at) VALUES (50000, ?, ?, ?, ?, 'matcher', ?, ?)",
                   (sav, d, cur, status, NOW, decided))


@pytest.mark.parametrize("score", [101, -1, 0.5])
def test_score_is_integer_0_to_100(db: sqlite3.Connection, score: object) -> None:
    sav, cur = two_accounts(db)
    d = add_txn(db, sav, "debit", 50000)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        db.execute("INSERT INTO transfer_link (amount_paise, debit_account_id, debit_txn_id, credit_account_id,"
                   " status, source, score, created_at) VALUES (50000, ?, ?, ?, 'suggested', 'matcher', ?, ?)",
                   (sav, d, cur, score, NOW))


# --- one live link per row ---

@pytest.mark.parametrize("first", ["suggested", "confirmed"])
def test_row_in_at_most_one_live_link(db: sqlite3.Connection, first: str) -> None:
    sav, cur = two_accounts(db)
    d = add_txn(db, sav, "debit", 50000)
    c1, c2 = add_txn(db, cur, "credit", 50000), add_txn(db, cur, "credit", 50000, "2026-01-06")
    add_link(db, sav, cur, 50000, d, c1, first)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_link(db, sav, cur, 50000, d, c2)  # debit reused
    d2 = add_txn(db, sav, "debit", 50000, "2026-01-06")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_link(db, sav, cur, 50000, d2, c1)  # credit reused


def test_rejected_link_is_kept_and_does_not_block_a_new_one(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    d = add_txn(db, sav, "debit", 50000)
    c1, c2 = add_txn(db, cur, "credit", 50000), add_txn(db, cur, "credit", 50000, "2026-01-06")
    add_link(db, sav, cur, 50000, d, c1, "rejected")
    add_link(db, sav, cur, 50000, d, c2, "suggested")
    add_link(db, sav, cur, 50000, d, c1, "rejected")  # a rejection history may repeat
    assert count(db, "transfer_link") == 3


def test_live_link_rows_cannot_be_deleted(db: sqlite3.Connection) -> None:
    sav, cur = two_accounts(db)
    d, c = add_txn(db, sav, "debit", 50000), add_txn(db, cur, "credit", 50000)
    add_link(db, sav, cur, 50000, d, c, "confirmed")
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute('DELETE FROM "transaction" WHERE id = ?', (c,))
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM account WHERE id = ?", (cur,))


# --- one-sided links: SBI auto sweep (MOD) and cash ---

def test_sweep_out_links_savings_debit_to_the_deposit_account(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    sweep = add_txn(db, sav, "debit", 500000, narration="SWEEP TFR DR")
    add_link(db, sav, mod, 500000, sweep, None, "confirmed")
    assert db.execute('SELECT count(*) FROM "transaction" WHERE account_id = ?', (mod,)).fetchone() == (0,)


def test_reverse_sweep_links_deposit_to_savings_credit(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    back = add_txn(db, sav, "credit", 500000, narration="REVERSE SWEEP")  # label unconfirmed; invented
    add_link(db, mod, sav, 500000, None, back)


def test_one_sided_link_still_checks_its_row(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", bank="sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    sweep = add_txn(db, sav, "debit", 500000)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, sav, mod, 400000, sweep, None)  # wrong amount
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, mod, sav, 500000, None, sweep)  # a debit row as the credit leg
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_link(db, sav, 9999, 500000, sweep, None)  # no such account
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_link(db, sav, sav, 500000, sweep, None)


def test_several_one_sided_links_to_one_deposit(db: sqlite3.Connection) -> None:
    """NULL legs do not collide in the live-link unique indexes."""
    sav = add_account(db, "savings", bank="sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    for day in ("2026-01-05", "2026-02-05", "2026-03-05"):
        add_link(db, sav, mod, 500000, add_txn(db, sav, "debit", 500000, day), None, "confirmed")
    assert count(db, "transfer_link") == 3


def test_cash_withdrawal_links_to_cash_account(db: sqlite3.Connection) -> None:
    sav, cash = add_account(db), add_account(db, "cash", "Test Wallet", None)
    atm = add_txn(db, sav, "debit", 200000, narration="ATM WDL")
    add_link(db, sav, cash, 200000, atm, None)


# --- recurring series ---

def add_series(conn: sqlite3.Connection, account: int, party: int, direction: str = "debit",
               amount: object = 49900, cadence: str = "monthly", status: str = "suggested",
               due_day: object = None) -> int:
    return insert(
        conn,
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, due_day, expected_amount_paise,"
        " status, created_at, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (account, party, direction, cadence, due_day, amount, status, NOW, None if status == "suggested" else NOW),
    )


def add_member(conn: sqlite3.Connection, series: int, txn: int, account: int, direction: str = "debit") -> None:
    conn.execute("INSERT INTO recurring_series_txn (series_id, transaction_id, account_id, direction)"
                 " VALUES (?, ?, ?, ?)", (series, txn, account, direction))


def test_row_in_at_most_one_series(db: sqlite3.Connection) -> None:
    a, p = add_account(db), add_party(db)
    s1, s2 = add_series(db, a, p), add_series(db, a, p, amount=19900)
    t = add_txn(db, a, "debit", 49900)
    add_member(db, s1, t, a)
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_member(db, s2, t, a)
    add_member(db, s1, add_txn(db, a, "debit", 52000, "2026-02-05"), a)  # boundary: drifted amount is fine


def test_member_must_match_series_account_and_direction(db: sqlite3.Connection) -> None:
    a, b, p = add_account(db), add_account(db, "current", "Test Current"), add_party(db)
    s = add_series(db, a, p)
    credit, other = add_txn(db, a, "credit", 49900), add_txn(db, b, "debit", 49900)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_member(db, s, credit, a, "credit")  # series is a debit series
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_member(db, s, credit, a, "debit")  # row is a credit
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_member(db, s, other, a)  # row is in another account
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        add_member(db, 9999, add_txn(db, a, "debit", 49900, "2026-03-05"), a)


def test_series_key_unique_and_dismissed_kept(db: sqlite3.Connection) -> None:
    a, p = add_account(db), add_party(db)
    add_series(db, a, p, status="dismissed")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        add_series(db, a, p)  # a dismissed series is not suggested again
    add_series(db, a, p, cadence="yearly")  # boundary: another cadence
    add_series(db, a, p, direction="credit")  # boundary: another direction


@pytest.mark.parametrize(("direction", "amount", "cadence", "status"), [
    ("debit", 0, "monthly", "suggested"),
    ("debit", 499.5, "monthly", "suggested"),
    ("debit", 49900, "daily", "suggested"),
    ("debit", 49900, "monthly", "auto"),
    ("both", 49900, "monthly", "suggested"),
])
def test_series_rules(db: sqlite3.Connection, direction: str, amount: object, cadence: str, status: str) -> None:
    a, p = add_account(db), add_party(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_series(db, a, p, direction, amount, cadence, status)


@pytest.mark.parametrize("cadence", ["monthly", "quarterly", "half_yearly", "yearly"])
def test_series_cadences_with_fixed_or_flexible_day(db: sqlite3.Connection, cadence: str) -> None:
    a, p = add_account(db), add_party(db)
    add_series(db, a, p, cadence=cadence, due_day=31)  # EMI/SIP/subscription on a fixed day; 31 = month end
    add_series(db, a, p, cadence=cadence, amount=1500000)  # rent/insurance: once per period, day varies


@pytest.mark.parametrize(("cadence", "due_day"), [
    ("monthly", 0), ("monthly", 32), ("monthly", -1), ("monthly", 5.5), ("monthly", "5th"), ("weekly", 5),
])
def test_series_due_day_rules(db: sqlite3.Connection, cadence: str, due_day: object) -> None:
    a, p = add_account(db), add_party(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        add_series(db, a, p, cadence=cadence, due_day=due_day)


def test_membership_follows_series_and_row(db: sqlite3.Connection) -> None:
    a, p = add_account(db), add_party(db)
    s = add_series(db, a, p)
    t1, t2 = add_txn(db, a, "debit", 49900), add_txn(db, a, "debit", 49900, "2026-02-05")
    add_member(db, s, t1, a)
    add_member(db, s, t2, a)
    db.execute('DELETE FROM "transaction" WHERE id = ?', (t1,))
    assert count(db, "recurring_series_txn") == 1
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        db.execute("DELETE FROM party WHERE id = ?", (p,))  # merge must re-point series first
    db.execute("DELETE FROM recurring_series WHERE id = ?", (s,))
    assert count(db, "recurring_series_txn") == 0
    assert count(db, "transaction") == 1

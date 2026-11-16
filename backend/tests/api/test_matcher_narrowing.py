"""Reading only the rows the matcher can use gives the links and near misses that reading every free row gave.
The data is random but seeded, with many equal amounts and dates close together so pairs compete, and it is all
invented."""

import random
import sqlite3
from pathlib import Path

import pytest

from app.repo import parties
from app.repo import transfers as repo
from app.repo.db import connect
from app.services import transfers as service
from tests.repo.conftest import add_account, add_link, add_txn

# (narration, the channel the importer stores for it)
NARRATIONS = (
    ("IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER", "IMPS"),
    ("IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0001-TRANSFER", "IMPS"),
    ("UPI-TEST MERCHANT ONE-TESTMERCHANT@OKTEST-TESTBANK-1-PAYMENT", "UPI"),
    ("NEFT-TESTBANK00001-SOMEONE ELSE-REFUND", "NEFT"),
    ("SWEEP TFR DR   00000001 TO 00001 TESTBR", None),
    ("ATW-123456XXXXXX7890-TESTBANK-TESTCITY", "ATM"),
    ("CASH DEP TESTBR", "CASH"),
    ("CDM DEP TESTBR", "CDM"),
    ("plain text", None),
)
BARE = 0.15  # the share of rows with no stored channel, which the matcher reads from the text
AMOUNTS = tuple(range(1000, 61000, 1000))  # 60 amounts: some rows meet a partner, many do not
DATES = ["2026-03-%02d" % d for d in range(1, 15)] + ["2026-02-30", "2026-04-01"]


def build(conn: sqlite3.Connection, seed: int, cash_account: bool) -> None:
    rng = random.Random(seed)
    parties.add_alias(conn, parties.get_self_party(conn).id, "name", "Test Owner Name", "manual")
    sav, cur = add_account(conn), add_account(conn, "current", "Test Current", "indian_bank")
    accounts = [sav, cur, add_account(conn, "savings", "Test Second", "hdfc"),
                add_account(conn, "credit_card", "Test Card", "hdfc")]
    add_account(conn, "deposit", "Test MOD", "hdfc", parent=sav)
    if cash_account:
        add_account(conn, "cash", "Wallet", None)
    rows: list[tuple[int, int, str, int]] = []
    for _ in range(400):
        account, direction, amount = rng.choice(accounts), rng.choice(("debit", "credit")), rng.choice(AMOUNTS)
        narration, channel = rng.choice(NARRATIONS)
        if channel in (None, "ATM", "CASH", "CDM") and rng.random() < 0.5:
            amount = rng.randrange(10**5, 10**7)  # a sweep or cash row that has no partner
        txn = add_txn(conn, account, direction, amount, rng.choice(DATES), narration=narration,
                      balance=rng.randrange(10**6))
        conn.execute('UPDATE "transaction" SET channel = ? WHERE id = ?',
                     (None if rng.random() < BARE else channel, txn))
        rows.append((txn, account, direction, amount))
    taken: set[int] = set()
    linked = 0
    for d in (r for r in rows if r[2] == "debit"):
        for c in (r for r in rows if r[2] == "credit"):
            if d[3] == c[3] and d[1] != c[1] and not {d[0], c[0]} & taken and linked < 8:
                add_link(conn, d[1], c[1], d[3], d[0], c[0], "confirmed" if linked < 3 else "rejected")
                taken |= {d[0], c[0]}
                linked += 1


def outcome(conn: sqlite3.Connection) -> tuple[list[tuple[object, ...]], list[tuple[int, int]]]:
    links = [tuple(r) for r in conn.execute(
        "SELECT debit_txn_id, credit_txn_id, debit_account_id, credit_account_id, amount_paise, status, source, score"
        " FROM transfer_link ORDER BY id")]
    return links, [(d.id, c.id) for d, c in service.near_misses(conn)]


@pytest.mark.parametrize("seed", range(8))
def test_the_narrowed_read_gives_what_reading_every_free_row_gave(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    cash = seed % 2 == 1
    narrowed, everything = connect(str(tmp_path / "narrowed.db")), connect(str(tmp_path / "everything.db"))
    try:
        for conn in (narrowed, everything):
            build(conn, seed, cash)
        result = service.run_matcher(narrowed), outcome(narrowed)
        with monkeypatch.context() as full:
            full.setattr(repo, "matchable_rows", lambda conn, cash: repo.free_rows(conn))
            expected = service.run_matcher(everything), outcome(everything)
        assert result == expected
        assert result[0].suggested > 0 and result[0].sweeps > 0 and len(result[1][0]) > 8  # there is something to find
        assert (result[0].cash > 0) == cash
        assert len(repo.matchable_rows(narrowed, cash)) < len(repo.free_rows(narrowed)) * 0.8  # and it does narrow
    finally:
        narrowed.close()
        everything.close()

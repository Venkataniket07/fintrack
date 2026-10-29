"""Alias resolution: one party per counterparty, whatever the narration format. Invented data."""

import logging
import sqlite3
from pathlib import Path

import pytest

from app import config
from app.narration import parse
from app.repo import parties
from app.services import counterparties, imports, preview
from app.services import transactions as txn_service
from tests.api.test_commit_service import go
from tests.api.test_preview_service import make_account, run
from tests.repo.conftest import add_account, add_import, add_txn, attach, count

# One counterparty as three formats write it: a VPA row, an IMPS row with a masked number, a NEFT row.
UPI = "UPI-TEST SENDER ONE-SENDER1@AXL-UBIN0000001-428157026997-PAYMENT"
UPI_AGAIN = "UPI-TEST SENDER ONE INR-SENDER1@AXL-UBIN0000001-428157026998-GIFT"
UPI_RENAMED = "UPI-TESTSENDER-SENDER1@AXL-UBIN0000001-428157026999-GIFT"  # same VPA, another name
IMPS = "IMPS-428200000002-TEST SENDER ONE-UBIN-XXXXXXX1111-GIFT"
NEFT = "NEFT CR-UBIN0000001-TEST SENDER ONE-TEST USER ONE-UBINN52026070100001"
SBI = "DEP TFR   IMPS/412300000009/TEST SENDER ONE-XX111-UBIN/EMI 00001 TESTBR"  # 3 digits: no account alias
OTHER_HANDLE = "UPI-TEST SENDER ONE-SENDER2@OKAXIS-UBIN0000001-428157027001-PAYMENT"  # same name, another VPA
OTHER_PERSON = "UPI-TEST PAYEE TWO-PAYEE2@YBL-YESB0YBLUPI-428157027002-LUNCH"
MASK_ONLY = "IMPS-428200000003-TEST SENDER 1-UBIN-XXXXXXX1111-GIFT"  # the same account number, another spelling
ATM = "ATM WDL TEST BRANCH 000321"
OWN = "UPI-TEST OWNER NAME-OWNER9@YBL-YESB0YBLUPI-428157027003-SELF"


def rows(db: sqlite3.Connection, *narrations: str, account: int | None = None, imp: int | None = None) -> list[int]:
    acc = account or add_account(db)
    out = [add_txn(db, acc, "debit", 1000 + i, "2026-03-10", narration=n) for i, n in enumerate(narrations)]
    if imp is not None:
        for t in out:
            attach(db, imp, t)
    return out


def party_of(db: sqlite3.Connection, txn: int) -> tuple[int | None, str | None]:
    return db.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (txn,)).fetchone()


def groups(db: sqlite3.Connection) -> set[frozenset[int]]:
    """The partition of rows by party, comparable between two databases that number parties differently."""
    by: dict[int, set[int]] = {}
    for tid, pid in db.execute('SELECT id, party_id FROM "transaction" WHERE party_id IS NOT NULL'):
        by.setdefault(pid, set()).add(tid)
    return {frozenset(v) for v in by.values()}


@pytest.mark.parametrize("order", [(UPI, IMPS, NEFT, SBI), (NEFT, SBI, IMPS, UPI), (IMPS, UPI, SBI, NEFT)])
def test_one_counterparty_is_one_party_across_formats_whatever_the_order(db: sqlite3.Connection, order: tuple[str, ...]) -> None:
    ids = rows(db, *order)
    counterparties.backfill(db)
    assert len({party_of(db, t)[0] for t in ids}) == 1
    assert all(party_of(db, t)[1] == "auto" for t in ids)
    assert count(db, "party") == 2  # the user and one counterparty


def test_a_vpa_decides_even_when_the_name_differs(db: sqlite3.Connection) -> None:
    a, b, c = rows(db, UPI, UPI_AGAIN, UPI_RENAMED)
    counterparties.backfill(db)
    assert party_of(db, a)[0] == party_of(db, b)[0] == party_of(db, c)[0]


def test_two_handles_of_one_name_stay_two_parties(db: sqlite3.Connection) -> None:
    a, b = rows(db, UPI, OTHER_HANDLE)
    counterparties.backfill(db)
    assert party_of(db, a)[0] != party_of(db, b)[0]  # merging is the user's call (10.2)


def test_a_name_stays_with_its_first_owner(db: sqlite3.Connection) -> None:
    a, b, name_only = rows(db, UPI, OTHER_HANDLE, NEFT)
    counterparties.backfill(db)
    assert party_of(db, name_only)[0] == party_of(db, a)[0]
    assert party_of(db, b)[0] != party_of(db, a)[0]


def test_a_masked_account_number_decides_before_the_name(db: sqlite3.Connection) -> None:
    a, b = rows(db, IMPS, MASK_ONLY)
    counterparties.backfill(db)
    assert party_of(db, a)[0] == party_of(db, b)[0]


def test_three_visible_digits_identify_no_one(db: sqlite3.Connection) -> None:
    first, sbi = rows(db, "IMPS-1-TEST PERSON A-UBIN-XXXXXXX111-X", "DEP TFR   IMPS/1/TEST PERSON B-XX111-UBIN/EMI")
    counterparties.backfill(db)
    assert party_of(db, first)[0] != party_of(db, sbi)[0]
    assert not [a for a in _all_aliases(db) if a.kind == "account_no"]


def _all_aliases(db: sqlite3.Connection) -> list[parties.Alias]:
    return [a for (pid,) in db.execute("SELECT id FROM party").fetchall() for a in parties.list_aliases(db, pid)]


def test_a_new_party_is_a_merchant_with_auto_aliases_and_the_name_as_printed(db: sqlite3.Connection) -> None:
    (t,) = rows(db, UPI)
    counterparties.backfill(db)
    pid = party_of(db, t)[0]
    assert pid is not None
    p = parties.get_party(db, pid)
    assert p is not None and (p.kind, p.name) == ("merchant", "Test Sender One")
    assert {(a.kind, a.value, a.source) for a in parties.list_aliases(db, pid)} == {
        ("vpa", "sender1@axl", "auto"), ("name", "test sender one", "auto")}


def test_a_row_with_only_a_masked_number_is_named_by_it(db: sqlite3.Connection) -> None:
    (t,) = rows(db, "UPI-XXXXXXX4321-SBIN0000001-428157027004-RENT")
    counterparties.backfill(db)
    pid = party_of(db, t)[0]
    assert pid is not None
    p = parties.get_party(db, pid)
    assert p is not None and p.name == "XXXXXXX4321"


def test_rows_that_name_no_counterparty_get_no_party(db: sqlite3.Connection) -> None:
    (t,) = rows(db, ATM)
    r = counterparties.backfill(db)
    assert party_of(db, t) == (None, None) and r.rows == 0 and count(db, "party") == 1


def test_rows_in_the_users_own_name_get_the_self_party_and_the_self_aliases_do_not_grow(db: sqlite3.Connection) -> None:
    me = parties.get_self_party(db)
    parties.add_alias(db, me.id, "name", "Test Owner Name", "manual")
    before = parties.list_aliases(db, me.id)
    imps, upi = rows(db, "IMPS-428200000009-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER", OWN)
    counterparties.backfill(db)
    assert party_of(db, imps)[0] == party_of(db, upi)[0] == me.id
    assert parties.list_aliases(db, me.id) == before  # only the user adds to their own identity (the matcher reads them)


def test_a_person_the_user_chose_is_never_changed_and_does_not_stop_the_payee(db: sqlite3.Connection) -> None:
    person = parties.create_party(db, "person", "Test Person One")
    a, b = rows(db, UPI, UPI_AGAIN)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?', (person.id, a))
    db.execute('UPDATE "transaction" SET person_id = NULL, person_source = \'manual\' WHERE id = ?', (b,))  # "nobody"
    r = counterparties.backfill(db)
    assert r.rows == 2 and party_of(db, a)[0] == party_of(db, b)[0] is not None
    assert [tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (t,)).fetchone())
            for t in (a, b)] == [(person.id, "manual"), (None, "manual")]


def test_a_second_run_changes_nothing(db: sqlite3.Connection) -> None:
    rows(db, UPI, IMPS, NEFT, OTHER_PERSON, ATM)
    first = counterparties.backfill(db)
    snapshot = db.execute('SELECT id, party_id, party_source FROM "transaction" ORDER BY id').fetchall()
    n_parties = count(db, "party")
    second = counterparties.backfill(db)
    assert first.rows == 4 and second == counterparties.Resolved(0, 0)
    assert db.execute('SELECT id, party_id, party_source FROM "transaction" ORDER BY id').fetchall() == snapshot
    assert count(db, "party") == n_parties


def test_resolving_an_import_touches_only_its_rows(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    imp = add_import(db, acc)
    mine = rows(db, UPI, IMPS, account=acc, imp=imp)
    elsewhere = rows(db, OTHER_PERSON, account=acc)
    counterparties.after_import(db, imp)
    assert all(party_of(db, t)[1] == "auto" for t in mine)
    assert party_of(db, elsewhere[0]) == (None, None)


def test_the_hook_is_registered() -> None:
    assert counterparties.after_import in imports.POST_IMPORT_HOOKS


@pytest.fixture
def hooked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [counterparties.after_import])


def test_a_commit_gives_every_counterparty_row_a_party(db: sqlite3.Connection, fx: dict[str, bytes], hooked: None) -> None:
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    stored = db.execute('SELECT narration, party_id, party_source FROM "transaction"').fetchall()
    assert r.rows_new == len(stored) > 0
    for narration, pid, source in stored:
        n = parse(narration)
        named = n.vpa or n.account_no or n.name
        assert (pid is not None, source == "auto") == (bool(named), bool(named))


def test_a_commit_and_the_one_off_pass_give_the_same_parties(db: sqlite3.Connection, fx: dict[str, bytes], hooked: None) -> None:
    for name in ("hdfc_statement.xlsx", "indian_bank_statement.xlsx"):
        bank = "HDFC" if name.startswith("hdfc") else "Indian Bank"
        go(db, run(db, fx, name).token, account_id=make_account(db, bank=bank, number=None, name=bank))
    fresh = groups(db)
    names_fresh = sorted(r[0] for r in db.execute("SELECT name FROM party"))

    db.execute('UPDATE "transaction" SET party_id = NULL, party_source = NULL')
    db.execute("DELETE FROM party_alias")
    db.execute("DELETE FROM party WHERE kind <> 'self'")
    counterparties.backfill(db)
    assert groups(db) == fresh and fresh
    assert sorted(r[0] for r in db.execute("SELECT name FROM party")) == names_fresh


def test_a_failing_resolver_does_not_fail_the_import(db: sqlite3.Connection, fx: dict[str, bytes], hooked: None,
                                                     monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def boom(conn: sqlite3.Connection, import_id: int) -> counterparties.Resolved:
        raise RuntimeError("resolver broke")

    monkeypatch.setattr(counterparties, "resolve_import", boom)
    with caplog.at_level(logging.ERROR):
        r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    assert r.rows_new > 0 and count(db, "transaction") == r.rows_new
    assert any("counterpart" in rec.getMessage().lower() for rec in caplog.records)


def test_a_failure_part_way_leaves_no_half_resolved_import(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    acc = add_account(db)
    imp = add_import(db, acc)
    rows(db, UPI, IMPS, account=acc, imp=imp)
    real = parties.add_alias
    calls: list[int] = []

    def flaky(conn: sqlite3.Connection, party_id: int, kind: str, value: str, source: str) -> parties.Alias:
        calls.append(1)
        if len(calls) > 3:
            raise RuntimeError("disk full")
        return real(conn, party_id, kind, value, source)

    monkeypatch.setattr(parties, "add_alias", flaky)
    with pytest.raises(RuntimeError):
        counterparties.resolve_import(db, imp)
    assert db.execute('SELECT count(*) FROM "transaction" WHERE party_id IS NOT NULL').fetchone()[0] == 0
    assert count(db, "party") == 1 and count(db, "party_alias") == 0


def test_similar_rows_include_the_counterpart_in_other_formats(db: sqlite3.Connection) -> None:
    upi, imps, neft, stranger = rows(db, UPI, IMPS, NEFT, OTHER_PERSON)
    counterparties.backfill(db)
    s = txn_service.similar(db, upi)
    assert (s.basis, s.match) == ("vpa", "sender1@axl")
    assert {t.id for t in s.items} == {imps, neft}
    assert stranger not in {t.id for t in s.items}
    assert {t.id for t in txn_service.similar(db, neft).items} == {upi, imps}  # and the other way round


def test_similar_rows_without_parties_are_found_by_narration_as_before(db: sqlite3.Connection) -> None:
    a, b, _ = rows(db, UPI, UPI_AGAIN, IMPS)
    assert {t.id for t in txn_service.similar(db, a).items} == {b}  # nothing resolved yet: VPA only


def test_a_row_given_a_person_still_counts_for_its_counterparty(db: sqlite3.Connection) -> None:
    person = parties.create_party(db, "person", "Test Person One")
    a, b = rows(db, UPI, UPI_AGAIN)
    counterparties.backfill(db)
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?', (person.id, b))
    assert {t.id for t in txn_service.similar(db, a).items} == {b}  # for a category
    assert txn_service.similar(db, a, "person").items == []  # but its person was set by hand

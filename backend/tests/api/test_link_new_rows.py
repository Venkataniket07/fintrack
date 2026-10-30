"""After an import, new rows whose UPI ID has an owner get that person; rows known only by name or account number
wait for the user. All data is invented."""

import logging
import sqlite3

import pytest

from app.repo import links, transactions
from app.services import counterparties, imports
from app.services import links as link_service
from tests.repo.conftest import add_account, add_import, add_party, add_txn, attach, self_id

PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-6123456789{:02d}-RENT"
SAM = "UPI-TEST SAM TWO-SAM.TWO@OKTEST-TEST0000002-6123456789{:02d}-RENT"
IMPS = "IMPS-428200000003-TEST PAT ONE-TEST-XXXXXXX1111-GIFT"
NEFT = "NEFT CR-TEST0000001-TEST PAT ONE-TEST USER ONE-TESTN52026070100001"


def own(db: sqlite3.Connection, narration: str, owner: int) -> None:
    """Make `owner` the owner of the UPI ID in `narration`, as an earlier save would have."""
    acc = add_account(db, name="Test Earlier")
    t = add_txn(db, acc, narration=narration)
    counterparties.resolve_rows(db, [x for x in [transactions.get_transaction(db, t)] if x])
    alias = db.execute("SELECT id FROM party_alias WHERE kind = 'vpa' AND value = ?",
                       (narration.split("-")[2].lower(),)).fetchone()[0]
    kind = "mine" if owner == self_id(db) else "link"
    links.set_owner(db, alias, owner, links.create_save(db, kind, owner))


def new_import(db: sqlite3.Connection, *narrations: str) -> tuple[int, list[int]]:
    """A new import with one row per narration, resolved to payees the way the first hook does."""
    acc = add_account(db, name="Test Later")
    imp = add_import(db, acc)
    ids = [add_txn(db, acc, balance=1000 + n, narration=text) for n, text in enumerate(narrations)]
    for t in ids:
        attach(db, imp, t)
    counterparties.after_import(db, imp)
    return imp, ids


def person_of(db: sqlite3.Connection, txn: int) -> tuple[int | None, str | None]:
    return tuple(db.execute('SELECT person_id, person_source FROM "transaction" WHERE id = ?', (txn,)).fetchone())


def test_a_new_row_with_an_owned_upi_id_gets_that_person(db: sqlite3.Connection) -> None:
    pat = add_party(db, "Test Pat", "person")
    own(db, PAT.format(0), pat)
    imp, (row,) = new_import(db, PAT.format(1))
    payee = db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (row,)).fetchone()[0]
    assert link_service.link_new_rows(db, imp) == 1
    assert person_of(db, row) == (pat, "link")
    assert db.execute('SELECT party_id FROM "transaction" WHERE id = ?', (row,)).fetchone()[0] == payee


def test_a_row_known_only_by_account_number_or_name_waits_for_the_user(db: sqlite3.Connection) -> None:
    pat = add_party(db, "Test Pat", "person")
    own(db, PAT.format(0), pat)
    imp, ids = new_import(db, IMPS, NEFT)
    assert link_service.link_new_rows(db, imp) == 0
    assert [person_of(db, t) for t in ids] == [(None, None)] * 2


def test_a_upi_id_nobody_owns_is_left_alone(db: sqlite3.Connection) -> None:
    own(db, PAT.format(0), add_party(db, "Test Pat", "person"))
    imp, (row,) = new_import(db, SAM.format(1))
    assert link_service.link_new_rows(db, imp) == 0
    assert person_of(db, row) == (None, None)


def test_a_choice_of_the_user_and_an_earlier_link_are_kept(db: sqlite3.Connection) -> None:
    pat, other = add_party(db, "Test Pat", "person"), add_party(db, "Test Other", "person")
    own(db, PAT.format(0), pat)
    imp, (chosen, nobody, linked) = new_import(db, PAT.format(1), PAT.format(2), PAT.format(3))
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?', (other, chosen))
    db.execute('UPDATE "transaction" SET person_id = NULL, person_source = \'manual\' WHERE id = ?', (nobody,))
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?', (other, linked))
    assert link_service.link_new_rows(db, imp) == 0
    assert [person_of(db, t) for t in (chosen, nobody, linked)] == [(other, "manual"), (None, "manual"), (other, "link")]


def test_a_upi_id_that_is_yours_gives_no_person(db: sqlite3.Connection) -> None:
    own(db, PAT.format(0), self_id(db))
    imp, (row,) = new_import(db, PAT.format(1))
    assert link_service.link_new_rows(db, imp) == 0
    assert person_of(db, row) == (None, None)


def test_only_the_rows_of_that_import_are_touched_and_a_second_run_changes_nothing(db: sqlite3.Connection) -> None:
    pat = add_party(db, "Test Pat", "person")
    own(db, PAT.format(0), pat)
    _, (elsewhere,) = new_import(db, PAT.format(1))
    imp, (mine,) = new_import(db, PAT.format(2))
    assert link_service.link_new_rows(db, imp) == 1
    assert link_service.link_new_rows(db, imp) == 0
    assert person_of(db, elsewhere) == (None, None) and person_of(db, mine) == (pat, "link")


def test_it_writes_no_log_entry_and_no_owner(db: sqlite3.Connection) -> None:
    own(db, PAT.format(0), add_party(db, "Test Pat", "person"))
    imp, _ = new_import(db, PAT.format(1))
    before = [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("link_save", "clue_owner", "link_save_row")]
    link_service.link_new_rows(db, imp)
    assert [db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("link_save", "clue_owner", "link_save_row")] == before


def test_the_hook_runs_after_the_one_that_gives_rows_their_payee() -> None:
    hooks = imports.POST_IMPORT_HOOKS
    assert hooks.index(counterparties.after_import) < hooks.index(link_service.after_import)


def test_a_failure_is_logged_and_does_not_reach_the_import(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                                         caplog: pytest.LogCaptureFixture) -> None:
    def boom(*_: object) -> int:
        raise RuntimeError("test failure")

    monkeypatch.setattr(link_service, "link_new_rows", boom)
    with caplog.at_level(logging.ERROR):
        link_service.after_import(db, 1)
    assert "link" in caplog.text

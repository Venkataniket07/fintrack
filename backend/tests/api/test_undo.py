"""Undo an import: service and route. Invented data."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, transactions
from app.repo.imports import get_import
from app.services import history, imports, preview, undo
from app.services.history import HistoryError
from app.services.undo import UndoError
from tests.api.test_commit_service import go
from tests.api.test_preview_service import make_account, run
from tests.repo.conftest import add_link, add_txn, count


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])
    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [])
    return tmp_path / "uploads"


def load(db: sqlite3.Connection, fx: dict[str, bytes], name: str, acc: int) -> imports.CommitResult:
    return go(db, run(db, fx, name).token, account_id=acc)


def link_for(db: sqlite3.Connection, acc: int, status: str) -> tuple[int, int]:
    """A link from the account's first debit to a new credit row in a second account. (txn id, link id)"""
    other = make_account(db, bank="Other Bank", number="XXXXXXXXXX0002", name="Other")
    t = next(t for t in transactions.list_transactions(db, acc) if t.direction == "debit")
    credit = add_txn(db, other, "credit", t.amount_paise, t.txn_date, 5_000_000)
    return t.id, add_link(db, acc, other, t.amount_paise, t.id, credit, status)


def code(exc: pytest.ExceptionInfo[HistoryError]) -> str:
    return exc.value.code


def test_undo_removes_the_rows_and_marks_the_import(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    res = undo.undo(db, r.import_id)
    assert (res.import_id, res.rows_removed, res.rows_kept) == (r.import_id, r.rows_new, 0)
    assert count(db, "transaction") == 0 and count(db, "import_transaction") == 0
    rec = get_import(db, r.import_id)
    assert rec is not None and rec.status == "undone" and rec.undone_at is not None
    assert (rec.rows_new, rec.account_id) == (r.rows_new, acc)  # the record stays as it was


def test_undo_keeps_the_stored_file(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    before = sorted(p.name for p in isolated.iterdir())
    undo.undo(db, r.import_id)
    assert sorted(p.name for p in isolated.iterdir()) == before and len(before) == 1
    item = history.list_history(db)[0]
    assert (item.status, item.file_stored) == ("undone", True)


def test_undo_removes_the_statement_snapshots_and_keeps_the_deposit(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    r = load(db, fx, "sbi_statement.xlsx", savings)
    assert r.deposit_account_id is not None
    held = count(db, "account_snapshot")
    assert held >= 1 and accounts.latest_snapshot(db, r.deposit_account_id) is not None
    res = undo.undo(db, r.import_id)
    assert res.snapshots_removed == held and count(db, "account_snapshot") == 0
    assert accounts.get_account(db, r.deposit_account_id) is not None  # the account is the user's, not the import's


def test_the_same_file_can_be_imported_again_after_an_undo(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    first = load(db, fx, "hdfc_statement.xlsx", acc)
    undo.undo(db, first.import_id)
    again = load(db, fx, "hdfc_statement.xlsx", acc)
    assert (again.rows_new, again.rows_duplicate) == (first.rows_new, 0)
    assert count(db, "account_snapshot") == 1


def test_an_undone_import_leaves_the_coverage(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    assert len(history.account_coverage(db)) == 1
    undo.undo(db, r.import_id)
    assert history.account_coverage(db) == []


def test_an_unknown_import_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(HistoryError) as e:
        undo.undo(db, 99)
    assert code(e) == "import_not_found"


def test_an_import_cannot_be_undone_twice(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    undo.undo(db, r.import_id)
    before = list(db.iterdump())
    with pytest.raises(UndoError) as e:
        undo.undo(db, r.import_id)
    assert code(e) == "already_undone" and list(db.iterdump()) == before


# Rows shared with another import are kept.
def test_rows_shared_with_another_import_are_kept(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    sheet = load(db, fx, "hdfc_statement.xlsx", acc)
    pdf = load(db, fx, "hdfc.pdf", acc)
    assert pdf.rows_new == 0 and pdf.rows_duplicate == sheet.rows_new  # the PDF carries the same rows
    res = undo.undo(db, pdf.import_id)
    assert (res.rows_removed, res.rows_kept) == (0, sheet.rows_new) and count(db, "transaction") == sheet.rows_new
    res = undo.undo(db, sheet.import_id)  # the PDF is undone, so now nothing else carries them
    assert (res.rows_removed, res.rows_kept) == (sheet.rows_new, 0) and count(db, "transaction") == 0


def test_the_first_import_can_be_undone_while_a_later_one_still_carries_its_rows(
        db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    sheet = load(db, fx, "hdfc_statement.xlsx", acc)
    pdf = load(db, fx, "hdfc.pdf", acc)
    res = undo.undo(db, sheet.import_id)
    assert (res.rows_removed, res.rows_kept) == (0, sheet.rows_new)
    assert count(db, "transaction") == sheet.rows_new
    assert db.execute("SELECT count(*) FROM import_transaction WHERE import_id = ?", (pdf.import_id,)).fetchone()[0] == sheet.rows_new
    assert db.execute("SELECT count(*) FROM import_transaction WHERE import_id = ?", (sheet.import_id,)).fetchone()[0] == 0


# Undo is blocked while a row is in a confirmed link.
def test_a_confirmed_link_blocks_the_undo(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "confirmed")
    before = list(db.iterdump())
    with pytest.raises(undo.ConfirmedLinks) as e:
        undo.undo(db, r.import_id)
    assert code(e) == "confirmed_links" and e.value.links == 1
    assert list(db.iterdump()) == before  # nothing was removed, not even the unconfirmed parts


def test_a_blocked_undo_runs_no_hook(db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [lambda conn, import_id: calls.append(import_id)])
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "confirmed")
    with pytest.raises(UndoError):
        undo.undo(db, r.import_id)
    assert calls == []


def test_a_confirmed_link_on_a_shared_row_does_not_block(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    load(db, fx, "hdfc_statement.xlsx", acc)
    pdf = load(db, fx, "hdfc.pdf", acc)
    link_for(db, acc, "confirmed")
    undo.undo(db, pdf.import_id)  # the sheet still carries every row, so the link keeps both legs
    assert count(db, "transfer_link") == 1


# Unlink the confirmed links, then undo.
def test_unlink_and_undo_removes_the_confirmed_link(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "confirmed")
    other_rows = count(db, "transaction") - r.rows_new
    res = undo.undo(db, r.import_id, unlink_transfers=True)
    assert (res.confirmed_links_removed, res.other_links_removed, res.rows_removed) == (1, 0, r.rows_new)
    assert count(db, "transfer_link") == 0
    assert count(db, "transaction") == other_rows == 1  # the other account's row is not part of this import


def test_the_other_row_of_an_unlinked_transfer_gives_up_self_transfer(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "confirmed")
    (other,) = [t for t in transactions.list_transactions(db) if t.account_id != acc]
    transactions.set_categories(db, [transactions.CategoryUpdate(other.id, other.channel, "self_transfer", "rule")])
    undo.undo(db, r.import_id, unlink_transfers=True)
    (left,) = transactions.list_transactions(db)
    assert (left.category_key, left.category_source) == (None, "none")


def test_unconfirmed_links_on_removed_rows_go_without_unlinking(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    t = [t for t in transactions.list_transactions(db, acc) if t.direction == "debit"]
    other = make_account(db, bank="Other Bank", number="XXXXXXXXXX0002", name="Other")
    for status, row in (("suggested", t[0]), ("rejected", t[1])):
        credit = add_txn(db, other, "credit", row.amount_paise, row.txn_date, 5_000_000 + row.id)
        add_link(db, acc, other, row.amount_paise, row.id, credit, status)
    res = undo.undo(db, r.import_id, confirm_edits=True)  # one of the two is a pair the user rejected
    assert (res.confirmed_links_removed, res.other_links_removed) == (0, 2) and count(db, "transfer_link") == 0


def test_a_one_sided_confirmed_link_is_removed_too(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    r = load(db, fx, "sbi_statement.xlsx", savings)
    assert r.deposit_account_id is not None
    t = next(t for t in transactions.list_transactions(db, savings) if t.direction == "debit")
    add_link(db, savings, r.deposit_account_id, t.amount_paise, t.id, None, "confirmed")  # a sweep into the deposit
    with pytest.raises(undo.ConfirmedLinks):
        undo.undo(db, r.import_id)
    assert undo.undo(db, r.import_id, unlink_transfers=True).confirmed_links_removed == 1


def test_the_post_undo_hooks_run_once_after_the_undo(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[int, str | None, int]] = []

    def hook(conn: sqlite3.Connection, import_id: int) -> None:
        rec = get_import(conn, import_id)
        seen.append((import_id, rec.status if rec else None, count(conn, "transaction")))

    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [hook])
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    undo.undo(db, r.import_id)
    assert seen == [(r.import_id, "undone", 0)]  # it sees the finished undo


def test_an_error_in_a_hook_is_not_hidden_and_the_undo_stays(db: sqlite3.Connection, fx: dict[str, bytes],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(conn: sqlite3.Connection, import_id: int) -> None:
        raise RuntimeError("hook failed")

    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [boom])
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    with pytest.raises(RuntimeError):
        undo.undo(db, r.import_id)
    rec = get_import(db, r.import_id)
    assert rec is not None and rec.status == "undone"


def api_import(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], name: str, acc: int) -> dict[str, int]:
    token = client.post("/api/imports/preview", files={"file": (name, fx[name])}).json()["token"]
    r = client.post("/api/imports/commit", json={"token": token, "account_id": acc})
    assert r.status_code == 200, r.text
    return r.json()


def test_post_undo_returns_the_counts(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = api_import(client, db, fx, "hdfc_statement.xlsx", acc)
    got = client.post(f"/api/imports/{r['import_id']}/undo")
    assert got.status_code == 200, got.text
    assert got.json() == {"import_id": r["import_id"], "rows_removed": r["rows_new"], "rows_kept": 0,
                          "snapshots_removed": 1, "confirmed_links_removed": 0, "other_links_removed": 0}
    assert client.get("/api/imports").json()[0]["status"] == "undone"


def test_post_undo_errors_carry_a_code(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    missing = client.post("/api/imports/99/undo")
    assert missing.status_code == 404 and missing.json()["detail"]["code"] == "import_not_found"
    acc = make_account(db)
    r = api_import(client, db, fx, "hdfc_statement.xlsx", acc)
    assert client.post(f"/api/imports/{r['import_id']}/undo").status_code == 200
    twice = client.post(f"/api/imports/{r['import_id']}/undo")
    assert twice.status_code == 409 and twice.json()["detail"]["code"] == "already_undone"


def test_post_undo_needs_the_unlink_flag_for_a_confirmed_link(client: TestClient, db: sqlite3.Connection,
                                                               fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = api_import(client, db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "confirmed")
    before = list(db.iterdump())
    blocked = client.post(f"/api/imports/{r['import_id']}/undo")
    assert blocked.status_code == 409 and blocked.json()["detail"]["code"] == "confirmed_links"
    assert list(db.iterdump()) == before
    ok = client.post(f"/api/imports/{r['import_id']}/undo?unlink_transfers=true")
    assert ok.status_code == 200 and ok.json()["confirmed_links_removed"] == 1


def test_the_undo_route_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/imports/1/undo").status_code == 401


# What an undo would drop of the user's own choices.
def edit_rows(db: sqlite3.Connection, import_id: int) -> list[int]:
    return [r[0] for r in db.execute(
        'SELECT t.id FROM "transaction" t JOIN import_transaction it ON it.transaction_id = t.id'
        " WHERE it.import_id = ? ORDER BY t.id", (import_id,))]


def hand_edit(db: sqlite3.Connection, ids: list[int]) -> None:
    """Rows 0 and 1 get a manual category, row 1 and 2 a note, row 3 a manual person."""
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id IN (?, ?)", ids[0:2])
    db.execute('UPDATE "transaction" SET note = ? WHERE id IN (?, ?)', ("test note", ids[1], ids[2]))
    db.execute('UPDATE "transaction" SET person_source = ? WHERE id = ?', ("manual", ids[3]))


def test_the_undo_preview_counts_the_hand_edits_it_would_drop(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    ids = edit_rows(db, r.import_id)
    hand_edit(db, ids)
    link_for(db, acc, "rejected")
    p = undo.undo_preview(db, r.import_id)
    assert (p.manual_category_rows, p.note_rows, p.manual_person_rows, p.rows_edited, p.rejected_pairs) == (2, 2, 1, 4, 1)


def test_the_undo_preview_is_zero_without_hand_edits(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "suggested")  # a suggestion is not the user's choice
    p = undo.undo_preview(db, r.import_id)
    assert (p.manual_category_rows, p.note_rows, p.manual_person_rows, p.rows_edited, p.rejected_pairs) == (0, 0, 0, 0, 0)


def test_edits_on_rows_another_import_keeps_are_not_counted(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    sheet = load(db, fx, "hdfc_statement.xlsx", acc)
    pdf = load(db, fx, "hdfc.pdf", acc)
    hand_edit(db, edit_rows(db, sheet.import_id))
    assert undo.undo_preview(db, pdf.import_id).rows_edited == 0  # the PDF removes no row
    assert undo.undo_preview(db, sheet.import_id).rows_edited == 0  # the PDF still carries them


def test_the_undo_preview_refuses_an_unknown_or_undone_import(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    with pytest.raises(HistoryError) as e:
        undo.undo_preview(db, 99)
    assert code(e) == "import_not_found"
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    undo.undo(db, r.import_id)
    with pytest.raises(UndoError) as e2:
        undo.undo_preview(db, r.import_id)
    assert code(e2) == "already_undone"


def test_the_undo_preview_route_returns_the_counts_and_changes_nothing(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    hand_edit(db, edit_rows(db, r.import_id))
    before = list(db.iterdump())
    res = client.get(f"/api/imports/{r.import_id}/undo-preview")
    assert res.status_code == 200
    assert res.json() == {"import_id": r.import_id, "manual_category_rows": 2, "note_rows": 2, "manual_person_rows": 1,
                          "rows_edited": 4, "rejected_pairs": 0}
    assert list(db.iterdump()) == before
    assert client.get("/api/imports/99/undo-preview").status_code == 404


def test_undo_is_refused_without_the_extra_confirm_when_hand_edits_would_go(
        db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    hand_edit(db, edit_rows(db, r.import_id))
    before = list(db.iterdump())
    with pytest.raises(UndoError) as e:
        undo.undo(db, r.import_id)
    assert code(e) == "hand_edits" and list(db.iterdump()) == before
    res = undo.undo(db, r.import_id, confirm_edits=True)
    assert res.rows_removed == r.rows_new and count(db, "transaction") == 0


def test_a_rejected_pair_alone_needs_the_extra_confirm(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "rejected")
    with pytest.raises(UndoError) as e:
        undo.undo(db, r.import_id)
    assert code(e) == "hand_edits"
    assert undo.undo(db, r.import_id, confirm_edits=True).other_links_removed == 1


def test_no_extra_confirm_is_needed_without_hand_edits(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = load(db, fx, "hdfc_statement.xlsx", acc)
    link_for(db, acc, "suggested")
    undo.undo(db, r.import_id)
    assert get_import(db, r.import_id).status == "undone"  # type: ignore[union-attr]


def test_the_undo_route_needs_confirm_edits_when_hand_edits_would_go(
        client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = load(db, fx, "hdfc_statement.xlsx", make_account(db))
    hand_edit(db, edit_rows(db, r.import_id))
    res = client.post(f"/api/imports/{r.import_id}/undo")
    assert res.status_code == 409 and res.json()["detail"]["code"] == "hand_edits"
    assert count(db, "transaction") == r.rows_new
    assert client.post(f"/api/imports/{r.import_id}/undo?confirm_edits=true").status_code == 200

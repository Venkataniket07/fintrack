"""Commit service: turn a held preview into an import. Invented data throughout."""

import hashlib
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from app import categorize, config, storage
from app.narration import parse
from app.repo import accounts, transactions
from app.repo import imports as imports_repo
from app.repo import rules as rules_repo
from app.rules.ruleset import RuleSet
from app.services import imports, preview, rules_mode, rules_seed
from app.services.imports import CommitError, CommitRequest, NewAccountRequest
from tests.api.test_preview_service import make_account, run
from tests.fixtures import statements as s
from tests.fixtures.make import PW
from tests.repo.conftest import count


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])
    return tmp_path / "uploads"


def files(uploads: Path) -> list[str]:
    return sorted(p.name for p in uploads.iterdir()) if uploads.exists() else []


def go(db: sqlite3.Connection, token: str, account_id: int | None = None, new_account: NewAccountRequest | None = None,
       bank: str | None = None, accept_breaks: bool = False, expected_rows_new: int | None = None,
       skip_deposit: bool = False) -> imports.CommitResult:
    return imports.commit(db, CommitRequest(token, account_id, new_account, bank, accept_breaks, expected_rows_new,
                                            skip_deposit))


def code(exc: pytest.ExceptionInfo[CommitError]) -> str:
    return exc.value.code


def test_committing_a_preview_gives_the_counts_it_showed(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    assert (p.account.status, p.rows_new, p.rows_duplicate) == ("matched", p.rows, 0)
    r = go(db, p.token, account_id=acc, expected_rows_new=p.rows_new)
    assert (r.rows, r.rows_new, r.rows_duplicate, r.counts_changed) == (p.rows, p.rows_new, 0, False)
    assert (r.account_id, r.account_created) == (acc, False)
    assert count(db, "transaction") == p.rows and count(db, "import_transaction") == p.rows
    assert files(isolated) == [p.file_hash] and r.file_stored is True
    assert hashlib.sha256((isolated / p.file_hash).read_bytes()).hexdigest() == p.file_hash


def test_the_import_row_records_the_file_and_the_checks(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    r = go(db, p.token, account_id=acc)
    row = db.execute('SELECT account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type, rows_new,'
                     " rows_duplicate, balance_check, balance_breaks, footer_opening_paise, footer_debits_paise,"
                     " footer_credits_paise, footer_closing_paise, footer_dr_count, footer_cr_count, file_size,"
                     ' period_from, period_to, breaks_accepted, status FROM "import" WHERE id = ?', (r.import_id,)).fetchone()
    assert row == (acc, "HDFC", "detected", 90, "hdfc_statement.xlsx", p.file_hash, "xlsx", p.rows, 0, "pass", 0,
                   p.footer["opening"], p.footer["debits"], p.footer["credits"], p.footer["closing"],
                   p.footer["dr_count"], p.footer["cr_count"], p.file_size, p.period_from, p.period_to, 0, "active")


def test_rows_are_stored_oldest_first_with_exact_paise(db: sqlite3.Connection, fx: dict[str, bytes],
                                                       hdfc_rows: list[s.Row]) -> None:
    acc = make_account(db)
    go(db, run(db, fx, "hdfc_statement_desc.xlsx").token, account_id=acc)  # a newest-first file
    got = [(t.txn_date, t.direction, t.amount_paise, t.balance_paise) for t in transactions.list_transactions(db, acc)]
    assert got == [(r.d.isoformat(), "debit" if r.dr else "credit", r.dr or r.cr, r.bal) for r in hdfc_rows]


def test_channel_and_category_are_set_by_the_rules(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    cats = categorize.active_categories()
    stored = transactions.list_transactions(db, acc)
    for t in stored:
        n = parse(t.narration)
        key, source = categorize.categorize(n, t.direction, cats)
        assert (t.channel, t.category_key, t.category_source) == (n.channel, key, source)
    assert any(t.category_source == "rule" for t in stored)  # the fixture has rows the rules know


def test_in_db_mode_the_stored_rules_set_the_category_as_the_file_does(db: sqlite3.Connection, fx: dict[str, bytes],
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    rules_seed.import_categories(db)
    rules_mode.set_mode(db, "db")
    acc = make_account(db)
    go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    cats = categorize.active_categories()
    stored = transactions.list_transactions(db, acc)
    for t in stored:
        n = parse(t.narration)
        assert (t.channel, t.category_key, t.category_source) == (n.channel, *categorize.categorize(n, t.direction, cats))
    assert any(t.category_source == "rule" for t in stored)


def test_in_db_mode_the_stored_rules_decide_not_the_file(db: sqlite3.Connection, fx: dict[str, bytes],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    rules_seed.import_categories(db)
    rs = RuleSet.model_validate({
        "categories": [{"key": "everything", "label": "Everything", "kind": "expense"}],
        "rules": [{"ref": "all", "priority": 10, "category": "everything",
                   "when": {"op": "equals", "field": "direction", "value": "debit"}}]})
    rules_repo.activate(db, rules_repo.create_draft(db, rs, source="user").id)
    rules_mode.set_mode(db, "db")
    acc = make_account(db)
    go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    stored = transactions.list_transactions(db, acc)
    assert {(t.direction, t.category_key) for t in stored} <= {("debit", "everything"), ("credit", None)}
    assert any(t.category_key == "everything" for t in stored)


def test_in_db_mode_a_rule_on_the_account_sees_an_account_made_by_the_commit(db: sqlite3.Connection, fx: dict[str, bytes],
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    rules_seed.import_categories(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    assert p.account.proposal is not None
    next_id = (db.execute("SELECT max(id) FROM account").fetchone()[0] or 0) + 1  # the account the commit will create
    rs = RuleSet.model_validate({
        "categories": [{"key": "mine", "label": "Mine", "kind": "expense"}],
        "rules": [{"ref": "acct", "priority": 10, "category": "mine",
                   "when": {"op": "all", "items": [{"op": "equals", "field": "account", "value": next_id},
                                                    {"op": "equals", "field": "direction", "value": "debit"}]}}]})
    rules_repo.activate(db, rules_repo.create_draft(db, rs, source="user").id)
    rules_mode.set_mode(db, "db")
    r = go(db, p.token, new_account=NewAccountRequest("savings", p.account.proposal.name))
    assert r.account_id == next_id
    assert any(t.category_key == "mine" for t in transactions.list_transactions(db, r.account_id))


def test_a_second_commit_adds_no_rows(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    first = go(db, p.token, account_id=acc)
    again = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc, expected_rows_new=first.rows_new)
    assert (again.rows_new, again.rows_duplicate, again.counts_changed) == (0, p.rows, True)
    assert again.file_stored is False and files(isolated) == [p.file_hash]
    assert count(db, "transaction") == p.rows and count(db, "import") == 2


def test_a_changed_count_is_reported(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    assert go(db, p.token, account_id=acc, expected_rows_new=p.rows - 1).counts_changed is True
    assert go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc).counts_changed is False  # nothing expected


def test_rows_added_between_preview_and_commit_change_the_counts(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    held = preview.held(p.token)
    transactions.insert_import(db, transactions.NewImport(acc, "HDFC", "detected", 90, "other.xlsx", "0" * 64, "xlsx"),
                               list(held.txns[:3]))
    r = go(db, p.token, account_id=acc, expected_rows_new=p.rows)
    assert (r.rows_new, r.rows_duplicate, r.counts_changed) == (p.rows - 3, 3, True)


def test_a_new_account_is_created_from_the_confirmed_proposal(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    assert p.account.proposal is not None
    r = go(db, p.token, new_account=NewAccountRequest("savings", p.account.proposal.name))
    assert r.account_created is True
    a = accounts.get_account(db, r.account_id)
    assert a is not None
    assert (a.kind, a.name, a.bank, a.account_no_masked) == ("savings", p.account.proposal.name, "HDFC", p.account_no_masked)
    assert transactions.list_transactions(db, a.id) and r.rows_new == p.rows


def test_the_user_can_name_the_new_account_and_pick_its_kind(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, new_account=NewAccountRequest("current", "  Shop account "))
    a = accounts.get_account(db, r.account_id)
    assert a is not None and (a.kind, a.name) == ("current", "Shop account")


def test_a_second_import_matches_the_account_the_first_created(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, new_account=NewAccountRequest("savings", "Test HDFC"))
    p = run(db, fx, "hdfc_statement.xlsx")
    assert (p.account.status, p.account.account_id, p.rows_duplicate) == ("matched", r.account_id, p.rows)


def test_the_holder_name_is_suggested_once(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    first = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    again = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    a = accounts.get_account(db, acc)
    assert a is not None and (a.holder_name, a.holder_name_status) == ("TEST USER ONE", "suggested")
    assert (first.holder_name_suggested, again.holder_name_suggested) == (True, False)


def test_the_bank_override_is_recorded_as_the_users_choice(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db, bank="SBI", number=None)
    p = run(db, fx, "hdfc_statement.xlsx", bank="SBI")
    r = go(db, p.token, account_id=acc, bank="sbi")
    assert db.execute('SELECT bank, bank_source, bank_confidence FROM "import" WHERE id = ?',
                      (r.import_id,)).fetchone() == ("SBI", "user", None)


def test_a_statement_without_a_bank_needs_one(db: sqlite3.Connection) -> None:
    csv = b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"
    token = preview.preview_file(db, "x.csv", csv, None, None).token
    acc = make_account(db, bank="HDFC", number=None)
    with pytest.raises(CommitError) as e:
        go(db, token, account_id=acc)
    assert code(e) == "bank_required"
    assert go(db, token, account_id=acc, bank="HDFC").rows == 1


# Each refusal writes nothing.
def refused(db: sqlite3.Connection, token: str, expected: str, uploads: Path, account_id: int | None = None,
            new_account: NewAccountRequest | None = None, bank: str | None = None) -> None:
    before = list(db.iterdump())
    with pytest.raises(preview.PreviewError) as e:  # CommitError is one; so are an expired token and an unknown bank
        go(db, token, account_id, new_account, bank)
    assert e.value.code == expected
    assert list(db.iterdump()) == before and files(uploads) == []


def test_an_unknown_token_is_refused(db: sqlite3.Connection, isolated: Path) -> None:
    refused(db, "no-such-token", "preview_expired", isolated, account_id=1)


def test_an_expired_token_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                     monkeypatch: pytest.MonkeyPatch) -> None:
    acc = make_account(db)
    now = [1000.0]
    monkeypatch.setattr(preview, "clock", lambda: now[0])
    token = run(db, fx, "hdfc_statement.xlsx").token
    now[0] += config.PREVIEW_TTL_SECONDS + 1
    refused(db, token, "preview_expired", isolated, account_id=acc)


def test_an_account_must_be_chosen_exactly_one_way(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db)
    token = run(db, fx, "hdfc_statement.xlsx").token
    refused(db, token, "account_required", isolated)
    refused(db, token, "account_required", isolated, account_id=acc, new_account=NewAccountRequest("savings", "X"))


def test_an_unknown_account_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "account_not_found", isolated, account_id=999)


@pytest.mark.parametrize("kind", ["cash", "deposit"])
def test_a_cash_or_deposit_account_cannot_take_a_statement(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                                           kind: str) -> None:
    acc = make_account(db, bank="HDFC" if kind == "deposit" else None, number=None, kind=kind)
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "wrong_account_kind", isolated, account_id=acc)


def test_an_account_of_another_bank_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db, bank="SBI", number=None)
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "bank_mismatch", isolated, account_id=acc)


def test_a_different_account_number_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db, number="XXXXXXXXXX0002")  # the statement prints ...0001
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "account_number_mismatch", isolated, account_id=acc)


def test_an_account_without_a_number_is_accepted(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db, number=None)
    assert go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc).rows > 0


def test_a_new_account_cannot_repeat_an_existing_number(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    make_account(db)
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "account_exists", isolated,
            new_account=NewAccountRequest("savings", "Another"))


@pytest.mark.parametrize("new", [NewAccountRequest("savings", "   "), NewAccountRequest("deposit", "X"),
                                 NewAccountRequest("cash", "X"), NewAccountRequest("nonsense", "X")])
def test_a_bad_new_account_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                      new: NewAccountRequest) -> None:
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "invalid_account", isolated, new_account=new)


def test_an_unknown_bank_override_is_refused(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db)
    refused(db, run(db, fx, "hdfc_statement.xlsx").token, "unknown_bank", isolated, account_id=acc, bank="Nowhere Bank")


def broken(db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> preview.Preview:
    rows = list(hdfc_rows)
    rows[3] = replace(rows[3], bal=rows[3].bal + 100)
    return preview.preview_file(db, "x.xlsx", s.hdfc_statement_xlsx(rows), None, None)


def test_a_failed_check_blocks_the_commit(db: sqlite3.Connection, hdfc_rows: list[s.Row], isolated: Path) -> None:
    acc = make_account(db)
    refused(db, broken(db, hdfc_rows).token, "balance_check_failed", isolated, account_id=acc)


def test_import_anyway_stores_the_rows_with_their_flags(db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> None:
    acc = make_account(db)
    p = broken(db, hdfc_rows)
    r = go(db, p.token, account_id=acc, accept_breaks=True)
    assert (r.balance_check, r.breaks_accepted) == ("fail", True)
    assert db.execute('SELECT balance_check, balance_breaks, breaks_accepted FROM "import" WHERE id = ?',
                      (r.import_id,)).fetchone() == ("fail", p.balance.problem_count, 1)
    flagged = [t[0] for t in db.execute('SELECT flags FROM "transaction" ORDER BY txn_date, id') if t[0]]
    assert flagged == ["balance-break", "balance-break"]


def test_accepting_breaks_on_a_clean_statement_records_nothing(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc, accept_breaks=True)
    assert (r.balance_check, r.breaks_accepted) == ("pass", False)


def test_no_orphan_file_after_a_failed_commit(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise sqlite3.OperationalError("disk full")

    monkeypatch.setattr(transactions, "insert_import", boom)
    p = run(db, fx, "hdfc_statement.xlsx")
    before = list(db.iterdump())
    with pytest.raises(sqlite3.OperationalError):
        go(db, p.token, new_account=NewAccountRequest("savings", "Test"))
    assert files(isolated) == [] and list(db.iterdump()) == before  # no file, and the new account is rolled back too


def test_a_failed_commit_keeps_a_file_another_import_uses(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    go(db, p.token, account_id=acc)
    second = run(db, fx, "hdfc_statement.xlsx")
    monkeypatch.setattr(accounts, "add_snapshot", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("late")))
    with pytest.raises(RuntimeError):
        go(db, second.token, account_id=acc)
    assert files(isolated) == [p.file_hash] and count(db, "import") == 1


def test_a_failure_after_the_rows_undoes_everything(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts, "suggest_holder_name", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("late")))
    before = list(db.iterdump())
    p = run(db, fx, "hdfc_statement.xlsx")
    with pytest.raises(RuntimeError):
        go(db, p.token, new_account=NewAccountRequest("savings", "Test"))
    assert list(db.iterdump()) == before and files(isolated) == []


def test_a_file_that_cannot_be_saved_is_reported(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path,
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    acc = make_account(db)
    monkeypatch.setattr(storage, "put", lambda data: (_ for _ in ()).throw(OSError("read-only")))
    p = run(db, fx, "hdfc_statement.xlsx")
    before = list(db.iterdump())
    with pytest.raises(CommitError) as e:
        go(db, p.token, account_id=acc)
    assert code(e) == "storage_failed" and list(db.iterdump()) == before


def test_the_password_is_never_stored(db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    acc = make_account(db)
    p = preview.preview_file(db, "hdfc_locked.pdf", fx["hdfc_locked.pdf"], PW, None)
    r = go(db, p.token, account_id=acc)
    assert r.rows > 0 and PW not in "\n".join(db.iterdump())
    assert (isolated / p.file_hash).read_bytes() == fx["hdfc_locked.pdf"]  # stored as uploaded, still encrypted


def test_the_footer_closing_balance_becomes_a_snapshot(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    r = go(db, p.token, account_id=acc)
    snap = accounts.latest_snapshot(db, acc)
    assert snap is not None
    assert (snap.snapshot_date, snap.balance_paise, snap.source, snap.import_id) == (
        p.period_to, p.footer["closing"], "statement_footer", r.import_id)


def test_importing_again_adds_no_second_snapshot(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    assert count(db, "account_snapshot") == 1


def test_a_mod_balance_creates_the_deposit_and_its_snapshot(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    p = run(db, fx, "sbi_statement.xlsx")
    r = go(db, p.token, account_id=savings)
    assert r.deposit_created is True and r.deposit_account_id is not None
    dep = accounts.get_account(db, r.deposit_account_id)
    assert dep is not None and (dep.kind, dep.bank, dep.parent_account_id) == ("deposit", "SBI", savings)
    snap = accounts.latest_snapshot(db, dep.id)
    assert snap is not None and (snap.snapshot_date, snap.balance_paise, snap.source, snap.import_id) == (
        "2026-10-21", 32_000_000, "statement_header", r.import_id)
    assert transactions.list_transactions(db, dep.id) == []  # the MOD balance is a snapshot, never rows


def test_an_existing_deposit_is_reused(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    dep = make_account(db, bank="SBI", number=None, kind="deposit", name="SBI MOD", parent=savings)
    r = go(db, run(db, fx, "sbi_statement.xlsx").token, account_id=savings)
    assert (r.deposit_account_id, r.deposit_created) == (dep, False)
    again = go(db, run(db, fx, "sbi_statement.xlsx").token, account_id=savings)
    assert again.deposit_account_id == dep and count(db, "account") == 2
    assert db.execute("SELECT count(*) FROM account_snapshot WHERE account_id = ?", (dep,)).fetchone()[0] == 1


def test_several_deposits_get_no_new_deposit_and_no_snapshot(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    # the printed MOD balance covers all of an account's deposits, so it belongs to none of them
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    for n in (1, 2):
        make_account(db, bank="SBI", number=None, kind="deposit", name=f"SBI MOD {n}", parent=savings)
    r = go(db, run(db, fx, "sbi_statement.xlsx").token, account_id=savings)
    assert (r.deposit_account_id, r.deposit_created) == (None, False) and count(db, "account") == 3
    assert db.execute("SELECT count(*) FROM account_snapshot WHERE source = 'statement_header'").fetchone()[0] == 0
    assert r.rows_new > 0  # the rows are imported as usual


def test_the_deposit_can_be_skipped(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    r = go(db, run(db, fx, "sbi_statement.xlsx").token, account_id=savings, skip_deposit=True)
    assert (r.deposit_account_id, r.deposit_created) == (None, False) and count(db, "account") == 1


def test_a_new_savings_account_and_its_deposit_are_created_together(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = go(db, run(db, fx, "sbi_statement.xlsx").token, new_account=NewAccountRequest("savings", "Test SBI"))
    dep = accounts.get_account(db, r.deposit_account_id or 0)
    assert dep is not None and dep.parent_account_id == r.account_id


def test_post_import_hooks_run_after_the_commit(db: sqlite3.Connection, fx: dict[str, bytes],
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[int, int]] = []
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS",
                        [lambda conn, import_id: seen.append((import_id, count(conn, "transaction")))])
    acc = make_account(db)
    p = run(db, fx, "hdfc_statement.xlsx")
    r = go(db, p.token, account_id=acc)
    assert seen == [(r.import_id, p.rows)]  # the rows were already committed when the hook ran


def test_the_result_says_every_step_after_the_import_finished(db: sqlite3.Connection, fx: dict[str, bytes],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True, lambda conn, import_id: True])
    assert go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db)).steps == "done"


def test_the_result_says_so_when_a_step_after_the_import_failed(db: sqlite3.Connection, fx: dict[str, bytes],
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []

    def later(conn: sqlite3.Connection, import_id: int) -> bool:
        ran.append(import_id)
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: False, later])
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    assert r.steps == "failed" and ran == [r.import_id]  # the import stands and the later step still ran
    assert imports_repo.awaiting_hooks(db) == [r.import_id]


def test_hooks_do_not_run_for_a_refused_commit(db: sqlite3.Connection, fx: dict[str, bytes],
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[int] = []
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: seen.append(import_id)])
    with pytest.raises(CommitError):
        go(db, run(db, fx, "hdfc_statement.xlsx").token)
    assert seen == []


def test_a_statement_number_is_saved_on_an_account_that_has_none(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db, number=None)
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    a = accounts.get_account(db, acc)
    assert a is not None and a.account_no_masked == "XXXXXXXXXX0001" and r.account_number_saved is True
    p = run(db, fx, "hdfc_statement.xlsx")  # the next preview now matches it
    assert (p.account.status, p.account.account_id) == ("matched", acc)


def test_an_account_that_has_a_number_keeps_it(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=acc)
    assert r.account_number_saved is False


def test_a_statement_that_prints_no_number_saves_none(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db, bank="Indian Bank", number=None)
    r = go(db, run(db, fx, "indian_bank_statement.xlsx").token, account_id=acc)  # this export prints no number
    a = accounts.get_account(db, acc)
    assert a is not None and a.account_no_masked is None and r.account_number_saved is False


def test_a_new_account_gets_the_number_when_it_is_created(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, new_account=NewAccountRequest("savings", "Test"))
    assert r.account_number_saved is False  # created with it, nothing to fill in

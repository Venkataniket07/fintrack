"""Preview service: parse, check and match one statement file. It writes nothing. Invented data throughout."""

import io
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from openpyxl import load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from app import config, parsers
from app.repo import accounts, parties, transactions
from app.services import preview
from app.services.preview import PreviewError
from tests.fixtures import statements as s
from tests.fixtures.make import PW

UPLOADS = Path(__file__).resolve().parents[3] / "uploads"


def make_account(db: sqlite3.Connection, bank: str | None = "HDFC", number: str | None = "XXXXXXXXXX0001",
                 kind: str = "savings", name: str = "Test Account", parent: int | None = None) -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, kind, name, bank, number, parent).id


def run(db: sqlite3.Connection, fx: dict[str, bytes], name: str, **kw: str | None) -> preview.Preview:
    return preview.preview_file(db, name, fx[name], kw.get("password"), kw.get("bank"))


@pytest.fixture(autouse=True)
def clean_store() -> None:
    preview.forget_all()


# The extension is never trusted.
def test_sniff_by_content(fx: dict[str, bytes]) -> None:
    assert preview.sniff(fx["hdfc.pdf"]) == "pdf"
    assert preview.sniff(fx["hdfc_statement.xlsx"]) == "xlsx"
    assert preview.sniff(b"\xd0\xcf\x11\xe0" + b"\x00" * 100) == "xls"
    assert preview.sniff(fx["hdfc.csv"]) == "csv"


@pytest.mark.parametrize("data", [b"", b"\x89PNG\r\n\x1a\n" + b"\x00" * 50, b"just some words, no table\x00", b"plain words only"])
def test_sniff_refuses_other_content(data: bytes) -> None:
    with pytest.raises(preview.UnsupportedFile):
        preview.sniff(data)


def test_a_spreadsheet_named_pdf_is_read_as_a_spreadsheet(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = preview.preview_file(db, "statement.pdf", fx["hdfc_statement.xlsx"], None, None)
    assert (p.file_type, p.bank) == ("xlsx", "HDFC")


def test_the_file_name_is_only_a_name(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = preview.preview_file(db, "C:\\Users\\someone\\..\\stmt.xlsx", fx["hdfc_statement.xlsx"], None, None)
    assert p.file_name == "stmt.xlsx"


def test_spreadsheet_preview(db: sqlite3.Connection, fx: dict[str, bytes], hdfc_rows: list[s.Row]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    assert (p.file_type, p.file_size, p.rows) == ("xlsx", len(fx["hdfc_statement.xlsx"]), len(hdfc_rows))
    assert len(p.file_hash) == 64 and p.token
    assert (p.bank, p.bank_source, p.bank_confidence) == ("HDFC", "detected", 90)
    assert {"HDFC", "SBI", "Indian Bank"} <= set(p.known_banks)
    assert (p.holder_name, p.account_no_masked) == ("TEST USER ONE", "XXXXXXXXXX0001")
    assert (p.period_from, p.period_to) == ("2026-07-01", "2026-09-30")
    t = p.totals
    assert t.debit_paise == sum(r.dr for r in hdfc_rows) and t.credit_paise == sum(r.cr for r in hdfc_rows)
    assert t.debit_count == sum(1 for r in hdfc_rows if r.dr) and t.credit_count == sum(1 for r in hdfc_rows if r.cr)
    assert (t.opening_paise, t.closing_paise) == (s.HDFC_OPENING, hdfc_rows[-1].bal)
    assert p.footer["closing"] == hdfc_rows[-1].bal
    assert p.balance.status == "pass" and p.balance.problem_count == 0 and p.balance.breaks == ()
    assert all(c.ok for c in p.balance.footer) and p.balance.footer


def test_rows_are_held_oldest_first_whichever_way_the_file_runs(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    up, down = run(db, fx, "hdfc_statement.xlsx"), run(db, fx, "hdfc_statement_desc.xlsx")
    a, b = preview.held(up.token), preview.held(down.token)
    assert [(t.txn_date, t.direction, t.amount_paise, t.balance_paise) for t in a.txns] == \
           [(t.txn_date, t.direction, t.amount_paise, t.balance_paise) for t in b.txns]
    assert a.txns[0].txn_date <= a.txns[-1].txn_date
    assert down.balance.status == "pass" and down.rows == up.rows


def test_held_rows_carry_exact_paise(db: sqlite3.Connection, fx: dict[str, bytes], hdfc_rows: list[s.Row]) -> None:
    held = preview.held(run(db, fx, "hdfc_statement.xlsx").token)
    got = [(t.txn_date, t.amount_paise if t.direction == "debit" else 0, t.amount_paise if t.direction == "credit" else 0,
            t.balance_paise) for t in held.txns]
    assert got == [(r.d.isoformat(), r.dr, r.cr, r.bal) for r in hdfc_rows]


def test_csv_previews(db: sqlite3.Connection, fx: dict[str, bytes], hdfc_rows: list[s.Row]) -> None:
    p = run(db, fx, "hdfc.csv")
    assert (p.file_type, p.rows) == ("csv", len(hdfc_rows))


def test_period_falls_back_to_first_and_last_row(db: sqlite3.Connection, fx: dict[str, bytes], indian_rows: list[s.Row]) -> None:
    p = run(db, fx, "indian_bank_statement.xlsx")  # the export prints no period
    assert (p.period_from, p.period_to) == (indian_rows[0].d.isoformat(), indian_rows[-1].d.isoformat())


def test_pdf_preview_matches_its_spreadsheet(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    xl, pdf = run(db, fx, "hdfc_statement.xlsx"), run(db, fx, "hdfc.pdf")
    assert (pdf.file_type, pdf.bank, pdf.rows) == ("pdf", "HDFC", xl.rows)
    assert pdf.totals == xl.totals and pdf.balance.status == "pass"


def test_a_balance_break_is_reported_with_its_row(db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> None:
    rows = list(hdfc_rows)
    rows[3] = replace(rows[3], bal=rows[3].bal + 100)
    p = preview.preview_file(db, "x.xlsx", s.hdfc_statement_xlsx(rows), None, None)
    assert p.balance.status == "fail"
    assert [b.row for b in p.balance.breaks] == [4, 5]  # the altered row, and the next one that no longer follows
    b = p.balance.breaks[0]
    assert (b.txn_date, b.debit_paise, b.credit_paise, b.balance_paise) == (
        rows[3].d.isoformat(), rows[3].dr, rows[3].cr, rows[3].bal)
    assert p.balance.problem_count >= len(p.balance.breaks)
    flags = preview.held(p.token).flags
    assert "balance-break" in flags[3] and "balance-break" in flags[4] and flags[0] == ()


def test_a_footer_mismatch_alone_fails_the_check_with_a_count(db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> None:
    rows = list(hdfc_rows)
    # a statement whose printed debit total is wrong while every balance still chains
    wb = load_workbook(io.BytesIO(s.hdfc_statement_xlsx(rows)))
    ws = wb.active
    assert isinstance(ws, Worksheet)
    for row in ws.iter_rows():
        for c in row:
            if c.value == "Debits":
                ws.cell(c.row + 1, c.column, (sum(r.dr for r in rows) + 500) / 100)
    buf = io.BytesIO()
    wb.save(buf)
    p = preview.preview_file(db, "x.xlsx", buf.getvalue(), None, None)
    assert p.balance.breaks == () and p.balance.status == "fail"
    assert [c.name for c in p.balance.footer if not c.ok] == ["footer debits"]
    assert p.balance.problem_count == 1  # a failed check always counts at least one (schema: fail needs breaks > 0)


def test_a_locked_pdf_needs_its_password(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    with pytest.raises(parsers.PasswordRequired):
        run(db, fx, "hdfc_locked.pdf")
    with pytest.raises(parsers.PasswordRequired):
        run(db, fx, "hdfc_locked.pdf", password="not-the-password")


def test_the_password_unlocks_and_is_not_kept(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_locked.pdf", password=PW)
    assert p.rows > 0
    held = preview.held(p.token)
    assert PW not in repr(held) and PW not in repr(p)
    assert held.data == fx["hdfc_locked.pdf"]  # kept as uploaded, for the file store


def test_a_file_over_the_size_limit_is_refused_before_parsing(db: sqlite3.Connection, fx: dict[str, bytes],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1000)
    monkeypatch.setattr(parsers, "parse_file", lambda *a, **k: pytest.fail("parsed an oversize file"))
    with pytest.raises(preview.FileTooLarge):
        run(db, fx, "hdfc_statement.xlsx")


def test_a_pdf_over_the_page_limit_is_refused(db: sqlite3.Connection, fx: dict[str, bytes],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 1)
    with pytest.raises(preview.TooManyPages):
        run(db, fx, "hdfc.pdf")


def test_a_file_with_too_many_rows_is_refused(db: sqlite3.Connection, fx: dict[str, bytes],
                                              monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_IMPORT_ROWS", 5)
    with pytest.raises(preview.TooManyRows):
        run(db, fx, "hdfc_statement.xlsx")


def test_an_encrypted_workbook_is_named_as_such(db: sqlite3.Connection) -> None:
    data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600 + "EncryptedPackage".encode("utf-16le")
    with pytest.raises(preview.EncryptedSpreadsheet):
        preview.preview_file(db, "locked.xlsx", data, None, None)


@pytest.mark.parametrize("data", [b"PK\x03\x04 not really a zip", b"%PDF-1.4 broken", b"\xd0\xcf\x11\xe0 broken"])
def test_a_broken_file_is_unreadable(db: sqlite3.Connection, data: bytes) -> None:
    with pytest.raises(preview.Unreadable):
        preview.preview_file(db, "x", data, None, None)


def test_a_file_with_no_transactions_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(PreviewError) as e:
        preview.preview_file(db, "x.csv", b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n", None, None)
    assert e.value.code in {"no_transactions", "unreadable"}


def test_preview_leaves_the_database_and_uploads_alone(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    make_account(db)
    before_db = list(db.iterdump())
    before_files = sorted(UPLOADS.rglob("*")) if UPLOADS.exists() else None
    run(db, fx, "hdfc_statement.xlsx")
    run(db, fx, "hdfc.pdf")
    run(db, fx, "hdfc_locked.pdf", password=PW)
    assert list(db.iterdump()) == before_db
    assert (sorted(UPLOADS.rglob("*")) if UPLOADS.exists() else None) == before_files


def test_no_account_proposes_a_new_one(db: sqlite3.Connection, fx: dict[str, bytes], hdfc_rows: list[s.Row]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    a = p.account
    assert (a.status, a.account_id, a.candidates) == ("proposed", None, ())
    assert a.proposal is not None
    assert (a.proposal.kind, a.proposal.bank, a.proposal.account_no_masked) == ("savings", "HDFC", "XXXXXXXXXX0001")
    assert a.proposal.name and "0001" in a.proposal.name
    assert (p.rows_new, p.rows_duplicate) == (len(hdfc_rows), 0)


def test_an_account_with_the_same_bank_and_number_is_matched(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    a = run(db, fx, "hdfc_statement.xlsx").account
    assert (a.status, a.account_id, a.proposal) == ("matched", acc, None)


def test_the_number_is_compared_by_its_last_four_digits_and_the_bank_ignoring_case(db: sqlite3.Connection,
                                                                                    fx: dict[str, bytes]) -> None:
    acc = make_account(db, bank="hdfc", number="xxxx 0001")
    a = run(db, fx, "hdfc_statement.xlsx").account
    assert (a.status, a.account_id) == ("matched", acc)


def test_a_different_number_is_a_different_account(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    make_account(db, number="XXXXXXXXXX0002")
    a = run(db, fx, "hdfc_statement.xlsx").account
    assert (a.status, a.candidates) == ("proposed", ())


def test_an_account_at_another_bank_or_of_another_kind_is_not_a_candidate(db: sqlite3.Connection,
                                                                            fx: dict[str, bytes]) -> None:
    make_account(db, bank="SBI")
    make_account(db, bank=None, number=None, kind="cash", name="Wallet")
    make_account(db, kind="deposit", number=None, name="Deposit")
    assert run(db, fx, "hdfc_statement.xlsx").account.status == "proposed"


def test_an_account_without_a_number_is_offered_not_assumed(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db, number=None)
    a = run(db, fx, "hdfc_statement.xlsx").account
    assert (a.status, a.account_id) == ("choose", None)
    assert [c.account_id for c in a.candidates] == [acc] and a.proposal is not None


def test_two_accounts_with_the_same_number_are_never_picked_for_the_user(db: sqlite3.Connection,
                                                                          fx: dict[str, bytes]) -> None:
    one, two = make_account(db, name="One"), make_account(db, name="Two")
    a = run(db, fx, "hdfc_statement.xlsx").account
    assert a.status == "choose" and [c.account_id for c in a.candidates] == [one, two]


def test_a_statement_without_a_number_never_matches_by_itself(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    # the Indian Bank export masks the number completely
    p = run(db, fx, "indian_bank_statement.xlsx")
    assert p.account_no_masked is None and p.account.status == "proposed"
    assert p.account.proposal is not None and p.account.proposal.account_no_masked is None
    only = make_account(db, bank="Indian Bank", number="XXXXXX0001")
    a = run(db, fx, "indian_bank_statement.xlsx").account
    assert (a.status, a.account_id, [c.account_id for c in a.candidates]) == ("choose", None, [only])


def test_duplicates_are_counted_against_the_matched_account(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    first = run(db, fx, "hdfc_statement.xlsx")
    transactions.insert_import(db, _new_import(acc, first), list(preview.held(first.token).txns))
    again = run(db, fx, "hdfc_statement.xlsx")
    assert (again.rows_new, again.rows_duplicate) == (0, again.rows)
    pdf = run(db, fx, "hdfc.pdf")  # the same period as a PDF: the dedupe key is the same
    assert (pdf.rows_new, pdf.rows_duplicate) == (0, pdf.rows)


def test_duplicates_are_counted_per_candidate_when_the_user_must_choose(db: sqlite3.Connection,
                                                                         fx: dict[str, bytes]) -> None:
    one, two = make_account(db, name="One"), make_account(db, name="Two")
    first = run(db, fx, "hdfc_statement.xlsx")
    transactions.insert_import(db, _new_import(one, first), list(preview.held(first.token).txns))
    again = run(db, fx, "hdfc_statement.xlsx")
    assert (again.rows_new, again.rows_duplicate) == (None, None)
    assert {c.account_id: c.rows_duplicate for c in again.account.candidates} == {one: again.rows, two: 0}


def test_an_earlier_import_of_the_same_file_is_reported(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    first = run(db, fx, "hdfc_statement.xlsx")
    assert first.already_imported is None
    res = transactions.insert_import(db, _new_import(acc, first), list(preview.held(first.token).txns))
    again = run(db, fx, "hdfc_statement.xlsx")
    assert again.already_imported is not None
    assert (again.already_imported.id, again.already_imported.account_id) == (res.import_id, acc)
    assert again.already_imported.created_at.endswith("+00:00")
    assert run(db, fx, "hdfc.pdf").already_imported is None  # a different file, even for the same period


def _new_import(account_id: int, p: preview.Preview) -> transactions.NewImport:
    assert p.bank is not None
    return transactions.NewImport(account_id=account_id, bank=p.bank, bank_source="detected", bank_confidence=None,
                                  file_name=p.file_name, file_hash=p.file_hash, file_type=p.file_type)


def test_a_mod_balance_proposes_a_deposit_account(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "sbi_statement.xlsx")
    d = p.deposit
    assert d is not None and (d.balance_paise, d.balance_date) == (32_000_000, "2026-10-21")
    assert d.account_id is None and d.proposal is not None
    assert (d.proposal.kind, d.proposal.bank, d.proposal.parent_account_id) == ("deposit", "SBI", None)


def test_the_deposit_points_at_the_matched_savings_account(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    d = run(db, fx, "sbi_statement.xlsx").deposit
    assert d is not None and d.proposal is not None and d.proposal.parent_account_id == savings


def test_an_existing_deposit_under_that_account_is_reused(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    dep = make_account(db, bank="SBI", number=None, kind="deposit", name="SBI MOD", parent=savings)
    d = run(db, fx, "sbi_statement.xlsx").deposit
    assert d is not None and (d.account_id, d.proposal) == (dep, None)


def test_several_deposits_under_that_account_are_not_guessed(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    for n in (1, 2):
        make_account(db, bank="SBI", number=None, kind="deposit", name=f"SBI MOD {n}", parent=savings)
    d = run(db, fx, "sbi_statement.xlsx").deposit
    assert d is not None and (d.account_id, d.proposal, d.ambiguous) == (None, None, True)
    assert (d.balance_paise, d.balance_date) == (32_000_000, "2026-10-21")  # the printed balance is still shown


def test_a_statement_without_a_mod_balance_has_no_deposit(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    assert run(db, fx, "hdfc_statement.xlsx").deposit is None


CSV_NO_BANK = b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"


def test_an_unrecognised_bank_needs_the_user(db: sqlite3.Connection) -> None:
    p = preview.preview_file(db, "x.csv", CSV_NO_BANK, None, None)
    assert (p.bank, p.bank_confidence, p.rows) == (None, None, 1)
    assert p.account.status == "needs_bank" and p.account.proposal is None


def test_the_override_names_the_bank_and_matches_accounts(db: sqlite3.Connection) -> None:
    acc = make_account(db, bank="SBI", number=None)
    p = preview.preview_file(db, "x.csv", CSV_NO_BANK, None, "sbi")
    assert (p.bank, p.bank_source, p.bank_confidence) == ("SBI", "user", None)
    assert p.account.status == "choose" and [c.account_id for c in p.account.candidates] == [acc]


def test_an_unknown_override_is_refused(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    with pytest.raises(preview.UnknownBank):
        run(db, fx, "hdfc_statement.xlsx", bank="Nowhere Bank")


def test_the_override_can_change_a_detected_bank(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx", bank="SBI")
    assert (p.bank, p.bank_source) == ("SBI", "user")
    assert preview.held(p.token).detected_bank == "HDFC"


def test_a_preview_can_be_read_again_with_another_bank(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    again = preview.get_preview(db, p.token, "Indian Bank")
    assert (again.token, again.rows, again.bank, again.bank_source) == (p.token, p.rows, "Indian Bank", "user")
    assert preview.get_preview(db, p.token, None).bank == "HDFC"


def test_an_unknown_token_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(preview.PreviewExpired):
        preview.get_preview(db, "no-such-token", None)


def test_a_preview_expires(db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    now = [1000.0]
    monkeypatch.setattr(preview, "clock", lambda: now[0])
    p = run(db, fx, "hdfc_statement.xlsx")
    now[0] += config.PREVIEW_TTL_SECONDS - 1
    assert preview.get_preview(db, p.token, None).token == p.token
    now[0] += 2
    with pytest.raises(preview.PreviewExpired):
        preview.get_preview(db, p.token, None)
    with pytest.raises(preview.PreviewExpired):
        preview.held(p.token)


def test_the_oldest_preview_is_dropped_past_the_limit(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PREVIEW_MAX_HELD", 2)
    first, second, third = (run(db, fx, "hdfc_statement.xlsx") for _ in range(3))
    with pytest.raises(preview.PreviewExpired):
        preview.held(first.token)
    assert preview.held(second.token) and preview.held(third.token)
    assert len({first.token, second.token, third.token}) == 3


def test_held_files_are_capped_in_total_size(db: sqlite3.Connection, fx: dict[str, bytes],
                                            monkeypatch: pytest.MonkeyPatch) -> None:
    size = len(fx["hdfc_statement.xlsx"])
    monkeypatch.setattr(config, "PREVIEW_ROW_BYTES", 0)
    monkeypatch.setattr(config, "PREVIEW_MAX_HELD_BYTES", size * 2 + 1)
    first, second, third = (run(db, fx, "hdfc_statement.xlsx") for _ in range(3))
    with pytest.raises(preview.PreviewExpired):
        preview.held(first.token)
    assert preview.held(second.token) and preview.held(third.token)


def test_held_previews_are_capped_by_their_parsed_rows_too(db: sqlite3.Connection, fx: dict[str, bytes],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    size = len(fx["hdfc_statement.xlsx"])
    monkeypatch.setattr(config, "PREVIEW_ROW_BYTES", 1_000_000)
    rows = run(db, fx, "hdfc_statement.xlsx").rows
    preview.forget_all()
    monkeypatch.setattr(config, "PREVIEW_MAX_HELD_BYTES", 2 * (size + rows * 1_000_000) + 1)
    first, second, third = (run(db, fx, "hdfc_statement.xlsx") for _ in range(3))
    with pytest.raises(preview.PreviewExpired):
        preview.held(first.token)  # the files alone would all fit; their rows do not
    assert preview.held(second.token) and preview.held(third.token)


def test_a_row_costs_nothing_when_the_estimate_is_zero(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    size = len(fx["hdfc_statement.xlsx"])
    monkeypatch.setattr(config, "PREVIEW_ROW_BYTES", 0)
    monkeypatch.setattr(config, "PREVIEW_MAX_HELD_BYTES", 3 * size + 1)
    kept = [run(db, fx, "hdfc_statement.xlsx") for _ in range(3)]
    assert all(preview.held(p.token) for p in kept)


def test_a_file_alone_over_the_total_cap_is_still_held(db: sqlite3.Connection, fx: dict[str, bytes],
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PREVIEW_MAX_HELD_BYTES", 10)  # lower than the file: the limit is per file elsewhere
    p = run(db, fx, "hdfc_statement.xlsx")
    assert preview.held(p.token).token == p.token


def test_rows_come_back_oldest_first_with_exact_paise(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      hdfc_rows: list[s.Row]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    page = preview.preview_rows(p.token, 0, 1000, False)
    assert page.total == len(hdfc_rows) == len(page.rows)
    assert [(r.file_row, r.txn_date, r.balance_paise) for r in page.rows] == \
           [(i + 1, r.d.isoformat(), r.bal) for i, r in enumerate(hdfc_rows)]
    first = page.rows[0]
    assert (first.direction, first.amount_paise, first.narration) == ("debit", hdfc_rows[0].dr, hdfc_rows[0].narr)


def test_rows_are_paged(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    whole = preview.preview_rows(p.token, 0, 1000, False)
    part = preview.preview_rows(p.token, 3, 4, False)
    assert part.total == whole.total and part.rows == whole.rows[3:7]
    assert preview.preview_rows(p.token, whole.total, 10, False).rows == ()


def test_file_row_numbers_follow_the_file_even_when_it_runs_newest_first(db: sqlite3.Connection,
                                                                         fx: dict[str, bytes]) -> None:
    up = preview.preview_rows(run(db, fx, "hdfc_statement.xlsx").token, 0, 1000, False)
    down = preview.preview_rows(run(db, fx, "hdfc_statement_desc.xlsx").token, 0, 1000, False)
    assert [r.file_row for r in down.rows] == [r.file_row for r in reversed(up.rows)]
    assert [(r.txn_date, r.amount_paise) for r in down.rows] == [(r.txn_date, r.amount_paise) for r in up.rows]


def test_flagged_rows_match_the_reported_breaks(db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> None:
    rows = list(hdfc_rows)
    rows[3] = replace(rows[3], bal=rows[3].bal + 100)
    p = preview.preview_file(db, "x.xlsx", s.hdfc_statement_xlsx(rows), None, None)
    page = preview.preview_rows(p.token, 0, 1000, True)
    assert [r.file_row for r in page.rows] == [b.row for b in p.balance.breaks]
    assert page.total == 2 and all(r.flags == ("balance-break",) for r in page.rows)


def test_rows_of_an_expired_preview_are_refused() -> None:
    with pytest.raises(preview.PreviewExpired):
        preview.preview_rows("no-such-token", 0, 10, False)


def test_forget_all_clears_every_preview(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    p = run(db, fx, "hdfc_statement.xlsx")
    preview.forget_all()
    with pytest.raises(preview.PreviewExpired):
        preview.held(p.token)


def test_a_bank_of_baroda_file_read_by_the_fallback_matches_its_account(db: sqlite3.Connection) -> None:
    acc = make_account(db, bank="Bank of Baroda", number=None)  # as a profile-read statement created it
    lines = ["Bank of Baroda", "Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance",
             "01/07/2026,TEST PAYMENT ONE,100.00,,900.00"]
    p = preview.preview_file(db, "baroda.csv", "\n".join(lines).encode(), None, None)
    assert (p.bank, p.bank_source) == ("Bank of Baroda", "detected")
    assert [c.account_id for c in p.account.candidates] == [acc]


def test_the_bank_list_names_each_bank_once(db: sqlite3.Connection) -> None:
    banks = preview.known_banks()
    assert "Bank of Baroda" in banks and "Indian Bank" in banks and "BoB" not in banks
    assert len({b.casefold() for b in banks}) == len(banks)


def test_the_preview_says_when_a_known_banks_layout_has_changed(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    data = fx["hdfc.csv"].replace(b"Withdrawal Amt.", b"Debit Amount")
    p = preview.preview_file(db, "hdfc.csv", data, None, None)
    assert (p.bank, p.layout_changed) == ("HDFC", "HDFC")
    assert preview.get_preview(db, p.token, None).layout_changed == "HDFC"
    assert run(db, fx, "hdfc.csv").layout_changed is None  # the same file as the bank prints it

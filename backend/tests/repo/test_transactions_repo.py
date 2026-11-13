"""repo.transactions: inserting an import with its rows, dedupe and row sharing between imports."""

import hashlib
import sqlite3
from dataclasses import replace

import pytest

from app.repo import accounts, parties, transactions
from app.repo.transactions import NewImport, NewTxn
from tests.repo.conftest import count


def account(db: sqlite3.Connection, name: str = "Test Savings") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", name, "hdfc").id


def imp(account_id: int, file_type: str = "xlsx", seed: str = "a") -> NewImport:
    return NewImport(account_id=account_id, bank="hdfc", bank_source="detected", bank_confidence=90,
                     file_name=f"statement.{file_type}", file_hash=hashlib.sha256(seed.encode()).hexdigest(),
                     file_type=file_type)


def row(date: str = "2026-01-05", direction: str = "debit", amount: int = 10000, balance: int | None = 90000,
        narration: str = "UPI-TEST MERCHANT ONE", ref: str | None = "REF0001") -> NewTxn:
    return NewTxn(txn_date=date, direction=direction, amount_paise=amount, balance_paise=balance,
                  narration=narration, ref_no=ref)


STATEMENT = [
    row("2026-01-05", "debit", 10000, 90000),
    row("2026-01-06", "credit", 50000, 140000, "NEFT-TEST EMPLOYER ONE"),
    row("2026-01-07", "debit", 2500, 137500, "UPI-TEST SHOP TWO"),
]


def links(db: sqlite3.Connection) -> set[tuple[int, int]]:
    return {(r[0], r[1]) for r in db.execute("SELECT import_id, transaction_id FROM import_transaction")}


def test_import_round_trip(db: sqlite3.Connection) -> None:
    a = account(db)
    res = transactions.insert_import(db, imp(a), STATEMENT)
    assert (res.rows_new, res.rows_duplicate) == (3, 0)
    stored = transactions.list_transactions(db, a)
    assert [(t.txn_date, t.direction, t.amount_paise, t.balance_paise, t.narration, t.ref_no) for t in stored] == [
        ("2026-01-05", "debit", 10000, 90000, "UPI-TEST MERCHANT ONE", "REF0001"),
        ("2026-01-06", "credit", 50000, 140000, "NEFT-TEST EMPLOYER ONE", "REF0001"),
        ("2026-01-07", "debit", 2500, 137500, "UPI-TEST SHOP TWO", "REF0001"),
    ]
    assert all(t.category_source == "none" and t.category_key is None and t.party_id is None for t in stored)
    assert links(db) == {(res.import_id, t.id) for t in stored}
    saved = db.execute('SELECT account_id, status, rows_new, rows_duplicate, balance_check, created_at FROM "import"'
                       " WHERE id = ?", (res.import_id,)).fetchone()
    assert saved[:5] == (a, "active", 3, 0, "not_run")
    assert saved[5].endswith("+00:00")


def test_import_metadata_and_footer_are_kept(db: sqlite3.Connection) -> None:
    a = account(db)
    meta = replace(imp(a), balance_check="pass", footer_opening_paise=100000, footer_debits_paise=12500,
                   footer_credits_paise=50000, footer_closing_paise=137500, footer_dr_count=2, footer_cr_count=1)
    res = transactions.insert_import(db, meta, STATEMENT)
    saved = db.execute('SELECT bank, bank_source, bank_confidence, file_type, balance_check, balance_breaks,'
                       " footer_opening_paise, footer_debits_paise, footer_credits_paise, footer_closing_paise,"
                       ' footer_dr_count, footer_cr_count FROM "import" WHERE id = ?', (res.import_id,)).fetchone()
    assert saved == ("hdfc", "detected", 90, "xlsx", "pass", 0, 100000, 12500, 50000, 137500, 2, 1)


def test_empty_import_is_recorded(db: sqlite3.Connection) -> None:
    res = transactions.insert_import(db, imp(account(db)), [])
    assert (res.rows_new, res.rows_duplicate) == (0, 0)
    assert count(db, "import") == 1 and count(db, "transaction") == 0


def test_reimporting_the_same_file_adds_no_rows(db: sqlite3.Connection) -> None:
    a = account(db)
    first = transactions.insert_import(db, imp(a), STATEMENT)
    again = transactions.insert_import(db, imp(a), STATEMENT)
    assert (again.rows_new, again.rows_duplicate) == (0, 3)
    assert count(db, "transaction") == 3 and count(db, "import") == 2
    ids = {t.id for t in transactions.list_transactions(db, a)}
    assert links(db) == {(i, t) for i in (first.import_id, again.import_id) for t in ids}


def test_pdf_and_spreadsheet_of_one_period_share_rows(db: sqlite3.Connection) -> None:
    a = account(db)
    sheet = transactions.insert_import(db, imp(a, "xlsx", "sheet"), STATEMENT)
    pdf_rows = [row(r.txn_date, r.direction, r.amount_paise, r.balance_paise, r.narration.lower() + " page 1", None)
                for r in STATEMENT]  # another wording and no reference, same identity
    pdf = transactions.insert_import(db, imp(a, "pdf", "pdf"), pdf_rows)
    assert (pdf.rows_new, pdf.rows_duplicate) == (0, 3)
    assert count(db, "transaction") == 3
    assert {i for i, _ in links(db)} == {sheet.import_id, pdf.import_id}
    assert transactions.list_transactions(db, a)[0].narration == "UPI-TEST MERCHANT ONE"  # first import wins


def test_overlapping_statements_add_only_the_new_rows(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a, seed="jan"), STATEMENT[:2])
    res = transactions.insert_import(db, imp(a, seed="jan-feb"), [*STATEMENT, row("2026-01-08", "debit", 100, 137400)])
    assert (res.rows_new, res.rows_duplicate) == (2, 2)
    assert count(db, "transaction") == 4


def test_identical_rows_in_a_file_are_all_kept(db: sqlite3.Connection) -> None:
    a = account(db)
    twin = row("2026-01-05", "debit", 10000, 90000)
    res = transactions.insert_import(db, imp(a), [twin, twin])  # _occ 0 and 1
    assert (res.rows_new, res.rows_duplicate) == (2, 0)
    again = transactions.insert_import(db, imp(a, seed="b"), [twin, twin])
    assert (again.rows_new, again.rows_duplicate) == (0, 2)
    third = transactions.insert_import(db, imp(a, seed="c"), [twin, twin, twin])  # boundary: one more than before
    assert (third.rows_new, third.rows_duplicate) == (1, 2)
    assert count(db, "transaction") == 3


def test_same_row_in_two_accounts_is_two_transactions(db: sqlite3.Connection) -> None:
    one, two = account(db), account(db, "Test Savings Two")
    transactions.insert_import(db, imp(one), STATEMENT)
    res = transactions.insert_import(db, imp(two, seed="two"), STATEMENT)
    assert res.rows_new == 3 and count(db, "transaction") == 6


def test_rows_without_a_balance_are_told_apart_by_narration(db: sqlite3.Connection) -> None:
    a = account(db)
    rows = [row(balance=None, narration="Cash Deposit One"), row(balance=None, narration="Cash Deposit Two")]
    assert transactions.insert_import(db, imp(a), rows).rows_new == 2
    again = transactions.insert_import(db, imp(a, seed="b"), [row(balance=None, narration="cash  deposit one")])
    assert (again.rows_new, again.rows_duplicate) == (0, 1)  # narration is normalised in the key


def test_a_different_balance_is_a_different_row(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row(balance=90000)])
    assert transactions.insert_import(db, imp(a, seed="b"), [row(balance=80000)]).rows_new == 1


def test_rows_must_come_oldest_first(db: sqlite3.Connection) -> None:
    a = account(db)
    with pytest.raises(ValueError, match="oldest first"):
        transactions.insert_import(db, imp(a), [row("2026-01-07"), row("2026-01-05", balance=80000)])
    transactions.insert_import(db, imp(a), [row("2026-01-05"), row("2026-01-05", balance=80000)])  # boundary: same day
    assert count(db, "transaction") == 2


@pytest.mark.parametrize("field,value", [("amount_paise", 100.5), ("amount_paise", True),
                                         ("balance_paise", 12.5), ("balance_paise", "12")])
def test_money_must_be_integer_paise(db: sqlite3.Connection, field: str, value: object) -> None:
    a = account(db)
    bad = replace(row(), **{field: value})
    with pytest.raises(TypeError, match="paise"):
        transactions.insert_import(db, imp(a), [bad])
    assert count(db, "import") == 0


def test_a_bad_row_leaves_nothing_behind(db: sqlite3.Connection) -> None:
    a = account(db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        transactions.insert_import(db, imp(a), [*STATEMENT, row("2026-01-08", amount=0, balance=137500)])
    assert (count(db, "import"), count(db, "transaction"), count(db, "import_transaction")) == (0, 0, 0)
    assert not db.in_transaction
    assert transactions.insert_import(db, imp(a), STATEMENT).rows_new == 3  # the connection is still usable


def test_unknown_account_is_refused(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        transactions.insert_import(db, imp(9999), STATEMENT)
    assert count(db, "import") == 0


def test_list_transactions_is_per_account_in_date_order(db: sqlite3.Connection) -> None:
    one, two = account(db), account(db, "Test Savings Two")
    transactions.insert_import(db, imp(one), STATEMENT)
    assert transactions.list_transactions(db, two) == []
    assert [t.txn_date for t in transactions.list_transactions(db, one)] == ["2026-01-05", "2026-01-06", "2026-01-07"]


def stored_ids(db: sqlite3.Connection, a: int) -> list[int]:
    return [t.id for t in transactions.list_transactions(db, a)]


def test_flags_are_read_back_as_a_tuple(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [
        replace(row("2026-01-05"), flags=("balance-break", "header-text")),
        row("2026-01-06", narration="UPI-TEST SHOP TWO"),
    ])
    got = transactions.list_transactions(db, a)
    assert [t.flags for t in got] == [("balance-break", "header-text"), ()]


def test_query_pages_newest_first_and_counts_the_filtered_set(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row(f"2026-01-0{d}", narration=f"UPI-TEST ROW {d}") for d in range(1, 6)])
    oldest_first = stored_ids(db, a)
    page, total, _ = transactions.query_transactions(db, transactions.TxnFilter(), 2, 1)
    assert ([t.id for t in page], total) == (oldest_first[::-1][1:3], 5)
    page, total, _ = transactions.query_transactions(db, transactions.TxnFilter(date_from="2026-01-04"), 10, 0)
    assert ([t.id for t in page], total) == (oldest_first[::-1][:2], 2)


def test_query_adds_up_every_matching_row_not_only_the_page(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), STATEMENT)
    _, total, amount = transactions.query_transactions(db, transactions.TxnFilter(), 1, 0)
    assert (total, amount) == (3, 10000 + 50000 + 2500)
    _, total, amount = transactions.query_transactions(db, transactions.TxnFilter(date_from="2026-01-06"), 1, 0)
    assert (total, amount) == (2, 50000 + 2500)
    assert transactions.query_transactions(db, transactions.TxnFilter(date_from="2030-01-01"), 10, 0) == ([], 0, 0)


def test_a_page_reads_the_filtered_rows_twice_at_most(db: sqlite3.Connection) -> None:
    """One query for the rows and one for the count and the sum together, however many rows match."""
    a = account(db)
    transactions.insert_import(db, imp(a), STATEMENT)
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    transactions.query_transactions(db, transactions.TxnFilter(), 10, 0)
    db.set_trace_callback(None)
    assert len([q for q in seen if q.lstrip().upper().startswith("SELECT")]) == 2


def test_set_manual_category_many_writes_all_or_nothing(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row(f"2026-01-0{d}", narration=f"UPI-TEST ROW {d}") for d in range(1, 4)])
    one, two, three = stored_ids(db, a)
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id = ?", (three,))

    with pytest.raises(transactions.StaleRows):
        transactions.set_manual_category_many(db, [one, two, three], "shopping")  # three is the user's own choice
    got = {t.id: (t.category_key, t.category_source) for t in transactions.list_transactions(db, a)}
    assert got == {one: (None, "none"), two: (None, "none"), three: ("food", "manual")}

    assert transactions.set_manual_category_many(db, [one, two], "shopping") == 2
    got = {t.id: (t.category_key, t.category_source) for t in transactions.list_transactions(db, a)}
    assert got == {one: ("shopping", "manual"), two: ("shopping", "manual"), three: ("food", "manual")}


def test_set_manual_category_many_changes_a_hand_set_row_only_when_named_apart(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row(f"2026-01-0{d}", narration=f"UPI-TEST ROW {d}") for d in range(1, 4)])
    free, hand, other = stored_ids(db, a)
    transactions.set_manual_category(db, hand, "food")
    transactions.set_manual_category(db, other, "food")

    with pytest.raises(transactions.StaleRows):
        transactions.set_manual_category_many(db, [free], "shopping", [hand, free + 100])  # one is gone
    with pytest.raises(transactions.StaleRows):
        transactions.set_manual_category_many(db, [], "shopping", [hand, free])  # free is not set by hand
    with pytest.raises(ValueError):
        transactions.set_manual_category_many(db, [hand], "shopping", [hand])
    assert transactions.category_before(db, [free, hand]) == [
        transactions.Earlier(free, None, "none"), transactions.Earlier(hand, "food", "manual")]

    assert transactions.set_manual_category_many(db, [free], "shopping", [hand]) == 2
    got = {t.id: t.category_key for t in transactions.list_transactions(db, a)}
    assert got == {free: "shopping", hand: "shopping", other: "food"}


def test_restore_categories_puts_back_only_rows_still_holding_the_applied_one(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row(f"2026-01-0{d}", narration=f"UPI-TEST ROW {d}") for d in range(1, 3)])
    one, two = stored_ids(db, a)
    earlier = transactions.category_before(db, [one, two])
    transactions.set_manual_category_many(db, [one, two], "shopping")
    transactions.set_manual_category(db, two, "food")  # chosen again afterwards
    assert transactions.restore_categories(db, earlier, "shopping") == 1
    got = {t.id: (t.category_key, t.category_source) for t in transactions.list_transactions(db, a)}
    assert got == {one: (None, "none"), two: ("food", "manual")}


def test_set_manual_category_many_refuses_a_missing_row(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row()])
    (only,) = stored_ids(db, a)
    with pytest.raises(transactions.StaleRows):
        transactions.set_manual_category_many(db, [only, only + 100], "shopping")
    assert transactions.list_transactions(db, a)[0].category_source == "none"


def test_narration_contains_skips_manual_rows_and_treats_like_characters_literally(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [
        row("2026-01-05", narration="UPI-A_B@YBL-X"), row("2026-01-06", narration="UPI-AXB@YBL-X"),
        row("2026-01-07", narration="UPI-A_B@YBL-Y"),
    ])
    first, _, third = stored_ids(db, a)
    transactions.set_manual_category(db, third, "food")
    assert [t.id for t in transactions.narration_contains(db, "a_b@ybl")] == [first]


def test_an_automatic_payee_fills_only_rows_without_one_whatever_person_was_chosen(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row("2026-01-05"), row("2026-01-06"), row("2026-01-07")])
    unset, chosen, nobody = stored_ids(db, a)
    person = parties.create_party(db, "person", "Test Person One").id
    shop = parties.create_party(db, "merchant", "Test Shop One").id
    transactions.set_manual_person(db, chosen, person)
    transactions.set_manual_person(db, nobody, None)  # "nobody" is still the user's choice
    assert [t.id for t in transactions.rows_without_party(db)] == [unset, chosen, nobody]
    assert [transactions.set_auto_party(db, t, shop) for t in (unset, chosen, nobody)] == [True, True, True]
    assert {t.id: (t.party_id, t.party_source, t.person_id, t.person_source)
            for t in transactions.list_transactions(db, a)} == {
        unset: (shop, "auto", None, None), chosen: (shop, "auto", person, "manual"),
        nobody: (shop, "auto", None, "manual")}
    assert transactions.rows_without_party(db) == []
    assert transactions.set_auto_party(db, unset, person) is False  # already resolved: not decided again


def test_a_linked_person_fills_only_rows_whose_person_nobody_chose(db: sqlite3.Connection) -> None:
    a = account(db)
    transactions.insert_import(db, imp(a), [row("2026-01-05"), row("2026-01-06"), row("2026-01-07")])
    unset, chosen, nobody = stored_ids(db, a)
    pat = parties.create_party(db, "person", "Test Person One").id
    sam = parties.create_party(db, "person", "Test Person Two").id
    transactions.set_manual_person(db, chosen, sam)
    transactions.set_manual_person(db, nobody, None)
    assert [transactions.set_linked_person(db, t, pat) for t in (unset, chosen, nobody)] == [True, False, False]
    assert {t.id: (t.person_id, t.person_source) for t in transactions.list_transactions(db, a)} == {
        unset: (pat, "link"), chosen: (sam, "manual"), nobody: (None, "manual")}


def test_rows_without_a_party_can_be_limited_to_one_import(db: sqlite3.Connection) -> None:
    a = account(db)
    first = transactions.insert_import(db, imp(a, seed="a"), [row("2026-01-05")])
    second = transactions.insert_import(db, imp(a, seed="b"), [row("2026-01-06", amount=20000, balance=70000)])
    one, two = stored_ids(db, a)
    assert [t.id for t in transactions.rows_without_party(db, second.import_id)] == [two]
    assert [t.id for t in transactions.rows_without_party(db, first.import_id)] == [one]
    assert [t.id for t in transactions.rows_without_party(db)] == [one, two]

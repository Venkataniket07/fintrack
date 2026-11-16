"""Search compatibility and index lifecycle, using only invented data."""
import sqlite3
from pathlib import Path
import shutil

import pytest

from app.repo import backup, erase
from app.repo.db import MIGRATIONS, connect, transaction
from app.repo.transactions import NewImport, NewTxn, TxnFilter, _where, insert_import, narration_contains, query_transactions
from tests.repo.conftest import add_account, add_party, add_txn


def found(db: sqlite3.Connection, text: str) -> set[int]:
    rows, total, amount = query_transactions(db, TxnFilter(text=text), 500, 0)
    assert total == len(rows)
    assert amount == sum(r.amount_paise for r in rows)
    return {r.id for r in rows}


def indexed(db: sqlite3.Connection, word: str) -> set[int]:
    return {r[0] for r in db.execute('SELECT rowid FROM transaction_search WHERE transaction_search MATCH ?',
                                    ('"' + word.replace('"', '""') + '"',))}


@pytest.mark.parametrize('text', ['gro', 'rocer', 'rocer gift', 'a', 'ab', '%', '_', '\\', 'a%b', 'a_b',
                                  'a\\b', '"OR"', 'NEAR(x)', '*-:', 'café', 'CAFÉ', 'भारत', 'abc\x00def'])
def test_matches_the_existing_literal_substring_search(db: sqlite3.Connection, text: str) -> None:
    account = add_account(db)
    payee = add_party(db, 'Green Grocer')
    person = add_party(db, 'Invented Person', kind='person')
    for i, narration in enumerate(['ABC abcdef', 'Café CAFÉ भारत', 'a%b a_b a\\b "OR" NEAR(x) *-:', 'ordinary']):
        row = add_txn(db, account, narration=narration)
        db.execute('UPDATE "transaction" SET note=?, party_id=?, person_id=?, person_source=\'manual\' WHERE id=?',
                   ('gift' if i == 0 else None, payee if i == 0 else None, person if i == 1 else None, row))
    terms, params = [], []
    for word in text.split():
        pattern = '%' + word.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        terms.append("(narration LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\'"
                     " OR party_id IN (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\')"
                     " OR person_id IN (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\'))")
        params.extend([pattern] * 4)
    expected = {r[0] for r in db.execute('SELECT id FROM "transaction" WHERE ' + ' AND '.join(terms), params)}
    assert found(db, text) == expected


def test_index_tracks_insert_edit_delete_and_rollback(db: sqlite3.Connection) -> None:
    account = add_account(db)
    row = add_txn(db, account, narration='originalneedle')
    assert indexed(db, 'originalneedle') == {row}
    db.execute('UPDATE "transaction" SET narration=?, note=? WHERE id=?', ('replacement', 'noteneedle', row))
    assert indexed(db, 'originalneedle') == set()
    assert indexed(db, 'noteneedle') == {row}
    with pytest.raises(ValueError), transaction(db):
        db.execute('UPDATE "transaction" SET note=? WHERE id=?', ('rolledback', row))
        add_txn(db, account, narration='rolledback')
        raise ValueError('rollback')
    assert indexed(db, 'rolledback') == set()
    assert indexed(db, 'noteneedle') == {row}
    with pytest.raises(ValueError), transaction(db):
        db.execute('DELETE FROM "transaction" WHERE id=?', (row,))
        raise ValueError('rollback')
    assert indexed(db, 'noteneedle') == {row}
    db.execute('UPDATE "transaction" SET note=NULL WHERE id=?', (row,))
    assert indexed(db, 'noteneedle') == set()
    db.execute('DELETE FROM "transaction" WHERE id=?', (row,))
    assert indexed(db, 'replacement') == set()
    db.execute("INSERT INTO transaction_search(transaction_search, rank) VALUES ('integrity-check', 1)")


def test_party_rename_reassignment_and_delete_are_immediate(db: sqlite3.Connection) -> None:
    account = add_account(db)
    party = add_party(db, 'Oldneedle')
    row = add_txn(db, account)
    db.execute('UPDATE "transaction" SET party_id=? WHERE id=?', (party, row))
    assert found(db, 'oldneedle') == {row}
    db.execute('UPDATE party SET name=? WHERE id=?', ('Newneedle', party))
    assert found(db, 'oldneedle') == set()
    assert found(db, 'newneedle') == {row}
    db.execute('UPDATE "transaction" SET party_id=NULL, person_id=?, person_source=\'manual\' WHERE id=?', (party, row))
    assert found(db, 'newneedle') == {row}
    db.execute('UPDATE "transaction" SET person_id=NULL WHERE id=?', (row,))
    db.execute('DELETE FROM party WHERE id=?', (party,))
    assert found(db, 'newneedle') == set()


def test_migration_backfills_existing_rows(tmp_path: Path) -> None:
    folder = tmp_path / 'old_migrations'
    folder.mkdir()
    for path in MIGRATIONS.glob('*.sql'):
        if int(path.name[:3]) < 18:
            shutil.copyfile(path, folder / path.name)
    path = str(tmp_path / 'old.db')
    db = connect(path, migrations_dir=folder)
    row = add_txn(db, add_account(db), narration='backfillneedle')
    db.close()
    db = connect(path)
    try:
        assert indexed(db, 'backfillneedle') == {row}
        assert found(db, 'fillneedle') == {row}
    finally:
        db.close()


def test_export_restore_and_erase_keep_a_consistent_index(db: sqlite3.Connection) -> None:
    row = add_txn(db, add_account(db), narration='restoreneedle')
    dumped = [(t, backup.table_columns(db, t), [list(r) for r in backup.dump_table(db, t)])
              for t in backup.EXPORT_TABLES]
    assert not any(t.startswith('transaction_search') for t in backup.table_names(db))
    erase.erase_all_rows(db)
    assert indexed(db, 'restoreneedle') == set()
    with transaction(db):
        backup.clear_seed(db)
        backup.defer_foreign_keys(db)
        for table, columns, rows in dumped:
            backup.load_rows(db, table, columns, rows)
    assert indexed(db, 'restoreneedle') == {row}
    assert found(db, 'restoreneedle') == {row}
    db.execute("INSERT INTO transaction_search(transaction_search, rank) VALUES ('integrity-check', 1)")


def test_selective_search_uses_the_index_and_keeps_paging_totals(db: sqlite3.Connection) -> None:
    account = add_account(db)
    ids = [add_txn(db, account, amount=100 + i, narration='needle') for i in range(3)]
    add_txn(db, account, narration='unrelated')
    rows, total, amount = query_transactions(db, TxnFilter(text='needle'), 1, 1)
    assert ([r.id for r in rows], total, amount) == ([ids[1]], 3, 303)
    where, params = _where(TxnFilter(text='needle'))
    plan = ' '.join(r[3] for r in db.execute('EXPLAIN QUERY PLAN SELECT id FROM "transaction"' + where, params))
    assert 'transaction_search VIRTUAL TABLE INDEX' in plan
    assert 'SEARCH transaction USING INTEGER PRIMARY KEY' in plan


def test_similar_rows_use_narration_only_and_respect_manual_choices(db: sqlite3.Connection) -> None:
    account = add_account(db)
    row = add_txn(db, account, narration='UPI-SYNTHETIC@BANK-REF')
    other = add_txn(db, account, narration='other')
    db.execute('UPDATE "transaction" SET note=? WHERE id=?', ('synthetic@bank', other))
    assert [r.id for r in narration_contains(db, 'synthetic@bank')] == [row]
    db.execute('UPDATE "transaction" SET category_source=\'manual\', category_key=\'test\' WHERE id=?', (row,))
    assert narration_contains(db, 'synthetic@bank') == []
    assert [r.id for r in narration_contains(db, 'synthetic@bank', include_manual=True)] == [row]


def test_broad_and_selective_words_keep_the_same_totals(db: sqlite3.Connection) -> None:
    account = add_account(db)
    with transaction(db):
        for i in range(4100):
            add_txn(db, account, amount=i + 1, narration='commonword' + (' selective' if i < 2 else ''))
    rows, total, amount = query_transactions(db, TxnFilter(text='commonword'), 1, 0)
    assert (len(rows), total, amount) == (1, 4100, 4100 * 4101 // 2)
    assert len(found(db, 'commonword selective')) == 2


def test_deduplicated_import_and_undo_leave_the_index_consistent(db: sqlite3.Connection, tmp_path: Path) -> None:
    from app.services.undo import undo

    account = add_account(db)
    imp = NewImport(account, 'HDFC', 'user', None, 'synthetic.csv', 'a' * 64, 'csv')
    rows = [NewTxn('2025-01-01', 'debit', 100, 900, 'dedupeneedle', None)]
    first = insert_import(db, imp, rows)
    second = insert_import(db, imp, rows)
    assert len(indexed(db, 'dedupeneedle')) == 1
    undo(db, first.import_id)
    assert len(found(db, 'dedupeneedle')) == 1
    copy_path = tmp_path / 'copy.db'
    backup.copy_database(db, copy_path)
    with sqlite3.connect(copy_path) as copy:
        assert len(found(copy, 'dedupeneedle')) == 1
        copy.execute("INSERT INTO transaction_search(transaction_search, rank) VALUES ('integrity-check', 1)")
    undo(db, second.import_id)
    assert indexed(db, 'dedupeneedle') == set()

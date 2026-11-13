"""The list page asks which of its rows would get a person suggested. The rows given to people are read once for the
page, not once per distinct name on it. All data is invented."""

import sqlite3

from app.repo import transactions as repo
from app.services.people import person_suggestions_for_row, rows_with_person_suggestion
from tests.repo.conftest import add_account, add_party, add_txn

WORDS = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet", "Kilo", "Lima"]


def narr(word: str) -> str:
    return f"UPI-TEST {word.upper()} STORE-{word.upper()}@OKTEST-TEST0000001-612345678901-PAY"


def page(db: sqlite3.Connection) -> tuple[list[repo.Transaction], int, int]:
    """Twelve unassigned rows with twelve different names, and one row of the first name given to a person."""
    acc = add_account(db)
    person = add_party(db, "Test Pat", "person")
    given = add_txn(db, acc, amount=5000, narration=narr(WORDS[0]))
    db.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?', (person, "link", given))
    ids = [add_txn(db, acc, amount=10000 + i, narration=narr(w)) for i, w in enumerate(WORDS)]
    rows = [t for i in ids if (t := repo.get_transaction(db, i)) is not None]
    return rows, ids[0], person


def count_reads(db: sqlite3.Connection, run: object) -> int:
    reads: list[str] = []
    db.set_trace_callback(lambda sql: reads.append(sql) if "GROUP BY person_id, narration" in sql else None)
    try:
        assert callable(run)
        run()
    finally:
        db.set_trace_callback(None)
    return len(reads)


def test_a_page_reads_the_rows_given_to_people_once(db: sqlite3.Connection) -> None:
    rows, _, _ = page(db)
    assert count_reads(db, lambda: rows_with_person_suggestion(db, rows)) == 1


def test_the_row_whose_name_is_on_a_given_row_is_the_one_suggested(db: sqlite3.Connection) -> None:
    rows, first, _ = page(db)
    assert rows_with_person_suggestion(db, rows) == {first}


def test_a_page_with_nothing_to_suggest_reads_nothing(db: sqlite3.Connection) -> None:
    rows, _, _ = page(db)
    for t in rows:
        db.execute('UPDATE "transaction" SET person_source = ? WHERE id = ?', ("manual", t.id))
    rows = [t for r in rows if (t := repo.get_transaction(db, r.id)) is not None]
    assert count_reads(db, lambda: rows_with_person_suggestion(db, rows)) == 0
    assert rows_with_person_suggestion(db, rows) == set()


def test_one_row_asked_alone_gives_the_same_answer(db: sqlite3.Connection) -> None:
    rows, first, person = page(db)
    assert [f.person_id for f in person_suggestions_for_row(db, first)] == [person]
    assert person_suggestions_for_row(db, rows[3].id) == []

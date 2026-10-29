"""Data moves that go with a migration: changes to stored rows that SQL alone cannot make. A move runs inside the
migration's transaction, so a failure leaves the database as it was, at the old version."""

import logging
import sqlite3
from collections.abc import Callable

from app.narration import parse
from app.repo import parties

log = logging.getLogger(__name__)


def move_persons(conn: sqlite3.Connection) -> None:
    """Migration 007: a person is a field of its own, apart from the payee.

    - A row whose party the user chose gets that person in `person_id` (source manual), and its payee is found again
      from the narration. A choice of nobody stays a manual empty person. A payee not found is left for the next
      resolver pass.
    - A row whose payee was merged into a person before is a confirmed link (source link) and keeps its party.
    - A series held under a person follows its rows to their payee, when they share one and the payee has no
      series of the same kind. Otherwise it stays where it is.
    """
    chosen = linked = 0
    persons: set[int] = set()
    rows = conn.execute(
        'SELECT t.id, t.narration, t.party_id, t.party_source, p.kind FROM "transaction" t'
        " LEFT JOIN party p ON p.id = t.party_id WHERE t.party_source = 'manual' OR p.kind = 'person'").fetchall()
    for tid, narration, party_id, source, kind in rows:
        if source == "manual":
            payee = parties.find_for_narration(conn, parse(narration))
            person = party_id if kind == "person" else None
            conn.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\', party_id = ?,'
                         " party_source = ? WHERE id = ?",
                         (person, payee and payee.id, payee and "auto", tid))
            chosen += 1
            if person is not None:
                persons.add(person)
        else:
            conn.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\' WHERE id = ?',
                         (party_id, tid))
            linked += 1
            persons.add(party_id)
    followed = sum(_follow_rows(conn, person) for person in sorted(persons))
    log.info("person move: %d rows chosen by hand, %d merged payees linked, %d series followed their rows",
             chosen, linked, followed)


def _follow_rows(conn: sqlite3.Connection, person: int) -> int:
    """Point each series held under `person` at the payee its rows now share; the number moved."""
    moved = 0
    for sid, account, direction, cadence, amount in conn.execute(
            "SELECT id, account_id, direction, cadence, expected_amount_paise FROM recurring_series"
            " WHERE party_id = ?", (person,)).fetchall():
        payees = {r[0] for r in conn.execute(
            'SELECT t.party_id FROM recurring_series_txn o JOIN "transaction" t ON t.id = o.transaction_id'
            " WHERE o.series_id = ?", (sid,))}
        if len(payees) != 1 or (payee := payees.pop()) is None or payee == person:
            continue
        taken = conn.execute("SELECT 1 FROM recurring_series WHERE account_id = ? AND party_id = ? AND direction = ?"
                             " AND cadence = ? AND expected_amount_paise = ?",
                             (account, payee, direction, cadence, amount)).fetchone()
        if taken is None:
            conn.execute("UPDATE recurring_series SET party_id = ? WHERE id = ?", (payee, sid))
            moved += 1
    return moved


AFTER: dict[int, Callable[[sqlite3.Connection], None]] = {7: move_persons}

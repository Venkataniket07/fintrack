"""Read-only counts for the measure tool. Every function returns numbers, never a name, amount or narration,
except `upi_id_counts`, which keys its counts by UPI ID and is for the screen only, `payee_names`, which the
tool turns into counts before anything is printed, and `vocabulary_rows`, whose narrations the tool reduces to
words for the screen."""

import sqlite3
from collections import Counter
from collections.abc import Iterator
from typing import NamedTuple

from ..narration import Narration, parse

Counts = dict[str, int | float]


def database_counts(conn: sqlite3.Connection) -> Counts:
    return {
        "accounts": conn.execute("SELECT count(*) FROM account").fetchone()[0],
        "transactions": conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0],
    }


def transfer_link_counts(conn: sqlite3.Connection) -> Counts:
    """Links the matcher made, by status, and the links the user made by hand (what the matcher missed)."""
    by_status = dict(conn.execute("SELECT status, count(*) FROM transfer_link WHERE source = 'matcher' GROUP BY status"))
    manual = conn.execute("SELECT count(*) FROM transfer_link WHERE source = 'manual' AND status = 'confirmed'")
    return {"suggested": by_status.get("suggested", 0), "confirmed": by_status.get("confirmed", 0),
            "rejected": by_status.get("rejected", 0), "manual_links": manual.fetchone()[0]}


def missed_transfer_counts(conn: sqlite3.Connection) -> Counts:
    """The transfers the matcher did not find: confirmed hand-made links, plus every "yes" answer. A yes made a
    hand-made link, so it is counted once, and still counts if the user unlinked it later."""
    yes = conn.execute("SELECT count(*) FROM review_label WHERE kind = 'missed_transfer' AND answer = 'yes'")
    new = conn.execute(
        "SELECT count(*) FROM review_label r WHERE r.kind = 'missed_transfer' AND r.answer = 'yes' AND NOT EXISTS ("
        " SELECT 1 FROM transfer_link l WHERE l.source = 'manual' AND l.status = 'confirmed'"
        " AND l.debit_txn_id = r.debit_txn_id AND l.credit_txn_id = r.credit_txn_id)")
    manual = conn.execute("SELECT count(*) FROM transfer_link WHERE source = 'manual' AND status = 'confirmed'")
    return {"yes_answers": yes.fetchone()[0], "missed_transfers": manual.fetchone()[0] + new.fetchone()[0]}


def confirmed_pair_counts(conn: sqlite3.Connection) -> Counts:
    """Two-sided confirmed links, and how many have the same non-blank reference number on both rows."""
    row = conn.execute(
        "SELECT count(*), coalesce(sum(nullif(trim(d.ref_no), '') = nullif(trim(c.ref_no), '')), 0)"
        ' FROM transfer_link l JOIN "transaction" d ON d.id = l.debit_txn_id JOIN "transaction" c ON c.id = l.credit_txn_id'
        " WHERE l.status = 'confirmed'").fetchone()
    return {"confirmed_pairs": row[0], "confirmed_shared_ref": row[1]}


def series_counts(conn: sqlite3.Connection) -> Counts:
    """Recurring series by decision. The detector makes every series, so there is no source to split on."""
    by_status = dict(conn.execute(
        "SELECT status, count(*) FROM recurring_series WHERE dropped_into_id IS NULL GROUP BY status"))
    return {status: by_status.get(status, 0) for status in ("suggested", "confirmed", "dismissed")}


def hand_set_counts(conn: sqlite3.Connection) -> Counts:
    """Rows whose party the user chose by hand (a person, or nobody), and the series held under a person."""
    person = conn.execute('SELECT count(*) FROM "transaction" t JOIN party p ON p.id = t.party_id'
                          " WHERE t.party_source = 'manual' AND p.kind = 'person'").fetchone()[0]
    nobody = conn.execute('SELECT count(*) FROM "transaction"'
                          " WHERE party_source = 'manual' AND party_id IS NULL").fetchone()[0]
    series = conn.execute("SELECT count(*) FROM recurring_series s JOIN party p ON p.id = s.party_id"
                          " WHERE p.kind = 'person' AND s.dropped_into_id IS NULL").fetchone()[0]
    return {"hand_set_persons": person, "hand_set_nobody": nobody, "series_under_a_person": series}


def payee_rows(conn: sqlite3.Connection, account_id: int, party_id: int, direction: str, amount_paise: int) -> int:
    """Rows of this account, direction and amount that still name `party_id`."""
    return conn.execute('SELECT count(*) FROM "transaction" WHERE account_id = ? AND party_id = ? AND direction = ?'
                        " AND amount_paise = ?", (account_id, party_id, direction, amount_paise)).fetchone()[0]


def parsed_narrations(conn: sqlite3.Connection) -> Iterator[Narration]:
    """Every row's narration, read as the importer reads it. Nothing of the row but the narration is returned."""
    for (narration,) in conn.execute('SELECT narration FROM "transaction"'):
        yield parse(narration)


def payee_names(conn: sqlite3.Connection) -> list[tuple[int, str, str]]:
    """(id, kind, name) of every party except the user's own."""
    return [(r[0], r[1], r[2]) for r in conn.execute("SELECT id, kind, name FROM party WHERE kind <> 'self' AND merged_into_id IS NULL ORDER BY id")]


def upi_id_counts(conn: sqlite3.Connection) -> Counter[str]:
    """Rows per UPI ID. Rows without one are not counted."""
    return Counter(n.vpa for n in parsed_narrations(conn) if n.vpa)


class VocabularyRow(NamedTuple):
    id: int
    direction: str
    narration: str
    category_key: str | None
    category_source: str


def vocabulary_rows(conn: sqlite3.Connection) -> Iterator[VocabularyRow]:
    """Every row whose payee is not a person or the user, so a personal name cannot reach a word list. The narration
    is for the rules to read, never to print."""
    for r in conn.execute(
            'SELECT t.id, t.direction, t.narration, t.category_key, t.category_source FROM "transaction" t'
            " LEFT JOIN party p ON p.id = t.party_id WHERE p.kind IS NULL OR p.kind NOT IN ('person', 'self')"
            " ORDER BY t.id"):
        yield VocabularyRow(r[0], r[1], r[2], r[3], r[4])


class CategoryRow(NamedTuple):
    txn_date: str
    direction: str
    amount_paise: int
    narration: str
    category_key: str | None
    category_source: str
    linked: bool  # in a confirmed transfer, so in no total


def category_rows(conn: sqlite3.Connection) -> Iterator[CategoryRow]:
    """Every row with what the totals need to place it. The narration is for the rules to read, never to print."""
    for r in conn.execute(
            "SELECT t.txn_date, t.direction, t.amount_paise, t.narration, t.category_key, t.category_source,"
            " EXISTS (SELECT 1 FROM transfer_link l WHERE l.status = 'confirmed'"
            "         AND t.id IN (l.debit_txn_id, l.credit_txn_id))"
            ' FROM "transaction" t ORDER BY t.id'):
        yield CategoryRow(r[0], r[1], r[2], r[3], r[4], r[5], bool(r[6]))

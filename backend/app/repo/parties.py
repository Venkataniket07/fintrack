"""Parties (the user, people, merchants, institutions) and the aliases that identify them."""

import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from dataclasses import dataclass, replace

from app.narration import Narration
from app.repo.db import clean_name, transaction, utc_now


class AliasConflict(ValueError):
    """The alias already identifies a different party."""


@dataclass(frozen=True)
class Party:
    id: int
    kind: str  # self | person | merchant | institution
    name: str


@dataclass(frozen=True)
class Alias:
    id: int
    party_id: int
    kind: str  # vpa | account_no | name
    value: str  # normalised, see normalise_alias
    source: str  # auto | manual


def _party(row: tuple[int, str, str] | None) -> Party | None:
    return None if row is None else Party(*row)


def get_self_party(conn: sqlite3.Connection) -> Party:
    """The user. schema.sql seeds it, so it always exists."""
    party = _party(conn.execute("SELECT id, kind, name FROM party WHERE kind = 'self'").fetchone())
    if party is None:
        raise RuntimeError("the self party is missing; the database was not built from schema.sql")
    return party


def create_party(conn: sqlite3.Connection, kind: str, name: str, entity_key: str | None = None) -> Party:
    name = clean_name(name)
    cur = conn.execute("INSERT INTO party (kind, name, entity_key) VALUES (?, ?, ?)", (kind, name, entity_key))
    assert cur.lastrowid is not None
    return Party(cur.lastrowid, kind, name)


def resolve(conn: sqlite3.Connection, party_id: int) -> int:
    """The party a merged one now stands for, however many merges deep; the id itself when it was not merged."""
    while (r := conn.execute("SELECT merged_into_id FROM party WHERE id = ?", (party_id,)).fetchone()) and r[0]:
        party_id = r[0]
    return party_id


def find_party_by_entity_key(conn: sqlite3.Connection, entity_key: str) -> Party | None:
    """The payee that stands for a known business. A merged payee keeps its key, so the key leads to the payee it
    was merged into."""
    r = conn.execute("SELECT id FROM party WHERE entity_key = ?", (entity_key,)).fetchone()
    return None if r is None else get_party(conn, resolve(conn, r[0]))


def get_party(conn: sqlite3.Connection, party_id: int) -> Party | None:
    """A party that has not been merged into another; a merged one is as good as gone to every caller."""
    return _party(conn.execute("SELECT id, kind, name FROM party WHERE id = ? AND merged_into_id IS NULL",
                               (party_id,)).fetchone())


def rename_party(conn: sqlite3.Connection, party_id: int, name: str) -> Party | None:
    name = clean_name(name)
    conn.execute("UPDATE party SET name = ? WHERE id = ?", (name, party_id))
    return get_party(conn, party_id)


def normalise_alias(kind: str, value: str) -> str:
    """Canonical text for an alias, so one identity is one row: VPAs lower-case, masked account
    numbers upper-case, names lower-case with single spaces."""
    if kind == "name":
        return " ".join(value.lower().split())
    squeezed = "".join(value.split())
    return squeezed.upper() if kind == "account_no" else squeezed.lower()


def _alias(row: tuple[int, int, str, str, str]) -> Alias:
    return Alias(*row)


def add_alias(conn: sqlite3.Connection, party_id: int, kind: str, value: str, source: str) -> Alias:
    """Attach an alias to a party. The same alias on the same party is a no-op that returns the
    existing row; one that already identifies another party raises AliasConflict."""
    value = normalise_alias(kind, value)
    if not value:
        raise ValueError("alias must not be blank")
    conn.execute(
        "INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
        (party_id, kind, value, source),
    )
    row = conn.execute(
        "SELECT id, party_id, kind, value, source FROM party_alias WHERE kind = ? AND value = ?", (kind, value)
    ).fetchone()
    alias = _alias(row)
    if alias.party_id != party_id:
        raise AliasConflict(f"{kind} alias already belongs to another party")
    return alias


def find_party_by_alias(conn: sqlite3.Connection, kind: str, value: str) -> Party | None:
    return _party(conn.execute(
        "SELECT p.id, p.kind, p.name FROM party_alias a JOIN party p ON p.id = a.party_id"
        " WHERE a.kind = ? AND a.value = ?", (kind, normalise_alias(kind, value))).fetchone())


def find_alias(conn: sqlite3.Connection, kind: str, value: str) -> Alias | None:
    row = conn.execute("SELECT id, party_id, kind, value, source FROM party_alias WHERE kind = ? AND value = ?",
                       (kind, normalise_alias(kind, value))).fetchone()
    return None if row is None else _alias(row)


def claim_holder_name(conn: sqlite3.Connection, name: str) -> None:
    """Give Self a verified name, taking over an automatic alias and its payee rows."""
    with transaction(conn):
        self_id = get_self_party(conn).id
        alias = find_alias(conn, "name", name)
        if alias is None:
            add_alias(conn, self_id, "name", name, "manual")
            return
        if alias.source == "manual":
            if alias.party_id != self_id:
                raise AliasConflict("name alias already belongs to another party")
            return
        conn.execute("UPDATE party_alias SET party_id = ?, source = 'manual' WHERE id = ?", (self_id, alias.id))
        if alias.party_id != self_id:
            conn.execute('UPDATE "transaction" SET party_id = ? WHERE party_id = ?', (self_id, alias.party_id))
            _delete_unreferenced_party(conn, alias.party_id)


def _delete_unreferenced_party(conn: sqlite3.Connection, party_id: int) -> None:
    """Delete an empty payee while preserving references, including link and merge history."""
    conn.execute("""
        DELETE FROM party WHERE id = :id AND entity_key IS NULL AND merged_into_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM party_alias WHERE party_id = :id)
          AND NOT EXISTS (SELECT 1 FROM "transaction" WHERE party_id = :id OR person_id = :id)
          AND NOT EXISTS (SELECT 1 FROM account WHERE owner_party_id = :id)
          AND NOT EXISTS (SELECT 1 FROM recurring_series WHERE party_id = :id)
          AND NOT EXISTS (SELECT 1 FROM clue_owner WHERE owner_party_id = :id)
          AND NOT EXISTS (SELECT 1 FROM clue_owner_prev WHERE owner_party_id = :id)
          AND NOT EXISTS (SELECT 1 FROM link_save WHERE owner_party_id = :id OR payee_id = :id)
          AND NOT EXISTS (SELECT 1 FROM link_save_row WHERE prev_person_id = :id)
          AND NOT EXISTS (SELECT 1 FROM party WHERE merged_into_id = :id)
          AND NOT EXISTS (SELECT 1 FROM party_merge WHERE source_id = :id OR target_id = :id)
          AND NOT EXISTS (SELECT 1 FROM party_apart WHERE low_id = :id OR high_id = :id)
        """, {"id": party_id})


def narration_keys(n: Narration) -> list[tuple[str, str]]:
    """The alias (kind, value) pairs a narration carries, strongest first."""
    found = (("vpa", n.vpa), ("account_no", n.account_no), ("name", n.name))
    return [(kind, value) for kind, value in found if value]


def find_for_narration(conn: sqlite3.Connection, n: Narration) -> Party | None:
    """The party that owns the narration's strongest known alias; None when no alias is known. Writes nothing.
    A row with a VPA never joins a party through its name or account number when that party already has a
    different VPA."""
    vpa = normalise_alias("vpa", n.vpa) if n.vpa else None
    for kind, value in narration_keys(n):
        party = find_party_by_alias(conn, kind, value)
        if party is None:
            continue
        if vpa and kind != "vpa" and any(a.kind == "vpa" and a.value != vpa for a in list_aliases(conn, party.id)):
            continue  # same name or account number, but already known by another handle
        return party
    return None


def list_vpa_aliases(conn: sqlite3.Connection) -> list[Alias]:
    rows = conn.execute("SELECT id, party_id, kind, value, source FROM party_alias WHERE kind = 'vpa' ORDER BY id")
    return [_alias(r) for r in rows]


def delete_alias(conn: sqlite3.Connection, alias_id: int) -> None:
    conn.execute("DELETE FROM party_alias WHERE id = ?", (alias_id,))


def list_aliases(conn: sqlite3.Connection, party_id: int) -> list[Alias]:
    rows = conn.execute(
        "SELECT id, party_id, kind, value, source FROM party_alias WHERE party_id = ? ORDER BY id", (party_id,))
    return [_alias(r) for r in rows]


_SUM = "COALESCE(SUM(amount_paise), 0)"
_DEBIT, _CREDIT = " AND t.direction = 'debit'", " AND t.direction = 'credit'"

# The rows given to each person, grouped once; a row whose payee is that person is already counted as payee.
_AS_PERSON = (
    "(SELECT person_id AS pid, COUNT(*) AS n,"
    " COALESCE(SUM(CASE WHEN direction = 'debit' THEN amount_paise END), 0) AS debit,"
    " COALESCE(SUM(CASE WHEN direction = 'credit' THEN amount_paise END), 0) AS credit"
    ' FROM "transaction" WHERE person_id IS NOT NULL AND party_id IS NOT person_id GROUP BY person_id)')


def _as_payee(agg: str = "COUNT(*)", extra: str = "") -> str:
    return f'(SELECT {agg} FROM "transaction" t WHERE t.party_id = p.id{extra})'


def _rows_of(agg: str = "COUNT(*)", extra: str = "") -> str:
    """A SQL term, for the party `p`, over the rows that name it as payee plus those given to it as person; a row
    with both counts once. Two lookups on their own indexes rather than one OR."""
    return (f'({_as_payee(agg, extra)}'
            f' + (SELECT {agg} FROM "transaction" t WHERE t.person_id = p.id AND t.party_id IS NOT p.id{extra}))')


@dataclass(frozen=True)
class Person:
    id: int
    name: str
    count: int  # rows given to this person, or whose payee it is


def list_people(conn: sqlite3.Connection) -> list[Person]:
    """Every party of kind person that has not been merged away, by name (any case), with how many rows name it."""
    rows = conn.execute(
        f"SELECT p.id, p.name, {_as_payee()} + COALESCE(pr.n, 0) FROM party p"
        f" LEFT JOIN {_AS_PERSON} pr ON pr.pid = p.id WHERE p.kind = 'person' AND p.merged_into_id IS NULL"
        " ORDER BY lower(p.name), p.id")
    return [Person(*r) for r in rows]


def find_person_by_name(conn: sqlite3.Connection, name: str) -> Person | None:
    """The person whose name equals `name` ignoring case (both with single spaces)."""
    r = conn.execute(
        f"SELECT p.id, p.name, {_rows_of()} FROM party p"
        " WHERE p.kind = 'person' AND p.merged_into_id IS NULL AND lower(p.name) = lower(?) ORDER BY p.id",
        (name,)).fetchone()
    return None if r is None else Person(*r)


@dataclass(frozen=True)
class LinkedPerson:
    person_id: int
    name: str
    rows: int  # rows of the payee that were given to this person


@dataclass(frozen=True)
class PartyStat:
    id: int
    kind: str
    name: str
    count: int  # rows whose payee or person it is
    debit_paise: int
    credit_paise: int
    aliases: int
    linked: tuple[LinkedPerson, ...] = ()  # the people the payee's rows were given to, most rows first


def _like(word: str) -> str:
    """`word` as a literal inside a LIKE pattern (ESCAPE '\\')."""
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


_WORD_TERM = (
    " AND (p.name LIKE ? ESCAPE '\\'"
    " OR EXISTS (SELECT 1 FROM party_alias a WHERE a.party_id = p.id AND a.value LIKE ? ESCAPE '\\')"
    ' OR EXISTS (SELECT 1 FROM "transaction" t WHERE t.party_id = p.id AND t.narration LIKE ? ESCAPE \'\\\')'
    ' OR EXISTS (SELECT 1 FROM "transaction" t WHERE t.person_id = p.id AND t.narration LIKE ? ESCAPE \'\\\'))'
)


def party_stats(conn: sqlite3.Connection, kind: str | None = None, party_id: int | None = None,
                text: str | None = None) -> list[PartyStat]:
    """Parties by name (any case) with their row counts and raw debit and credit totals, optionally of one kind
    or just one party. A row counts for its payee and for its person, once each, however they were set. A payee
    marked as the user's own is left out of a listing, but asked for by id it is still found. A merged party is
    never found. `text` keeps the parties that match every word of it, each in the name, a UPI ID or other alias, or
    the narration of a row they are payee or person of; the narration is looked at on its own index, and only when
    the name and aliases did not match."""
    words = (text or "").split()
    rows = conn.execute(
        f"SELECT p.id, p.kind, p.name, {_as_payee()} + COALESCE(pr.n, 0),"
        f" {_as_payee(_SUM, _DEBIT)} + COALESCE(pr.debit, 0), {_as_payee(_SUM, _CREDIT)} + COALESCE(pr.credit, 0),"
        " (SELECT COUNT(*) FROM party_alias a WHERE a.party_id = p.id)"
        f" FROM party p LEFT JOIN {_AS_PERSON} pr ON pr.pid = p.id WHERE p.merged_into_id IS NULL"
        " AND (? IS NULL OR p.kind = ?) AND (? IS NULL OR p.id = ?)"
        " AND (? IS NOT NULL OR NOT EXISTS (SELECT 1 FROM link_save s WHERE s.payee_id = p.id AND s.kind = 'mine'"
        " AND s.undone_at IS NULL))" + _WORD_TERM * len(words) + " ORDER BY lower(p.name), p.id",
        (kind, kind, party_id, party_id, party_id, *[_like(w) for w in words for _ in range(4)]))
    stats = [PartyStat(*r) for r in rows]
    linked = _linked_people(conn)
    return [replace(s, linked=linked.get(s.id, ())) for s in stats]


def _linked_people(conn: sqlite3.Connection) -> dict[int, tuple[LinkedPerson, ...]]:
    """For each payee, the people some of its rows were given to. A row whose payee is the person is not a link."""
    found: dict[int, list[LinkedPerson]] = {}
    for payee, person, name, n in conn.execute(
            'SELECT t.party_id, t.person_id, q.name, COUNT(*) FROM "transaction" t JOIN party q ON q.id = t.person_id'
            " WHERE t.person_id IS NOT NULL AND t.party_id IS NOT NULL AND t.party_id <> t.person_id"
            " GROUP BY t.party_id, t.person_id ORDER BY t.party_id, COUNT(*) DESC, lower(q.name), q.id"):
        found.setdefault(payee, []).append(LinkedPerson(person, name, n))
    return {k: tuple(v) for k, v in found.items()}


def find_person_by_name_except(conn: sqlite3.Connection, name: str, party_id: int) -> Person | None:
    """Another person (not `party_id`) whose name equals `name` ignoring case."""
    r = conn.execute(
        f"SELECT p.id, p.name, {_rows_of()} FROM party p"
        " WHERE p.kind = 'person' AND p.merged_into_id IS NULL AND p.id <> ? AND lower(p.name) = lower(?) ORDER BY p.id",
        (party_id, name)).fetchone()
    return None if r is None else Person(*r)


@dataclass(frozen=True)
class SharedSeries:
    """A recurring payment both payees have: same account, direction, cadence and amount."""
    source_series_id: int
    target_series_id: int
    account_id: int
    account_name: str
    direction: str
    cadence: str
    amount_paise: int
    source_status: str
    target_status: str


def shared_series(conn: sqlite3.Connection, source_id: int, target_id: int) -> list[SharedSeries]:
    """The recurring payments that moving the source's series to the target would duplicate."""
    return [SharedSeries(*r) for r in conn.execute(
        "SELECT s.id, t.id, s.account_id, a.name, s.direction, s.cadence, s.expected_amount_paise, s.status, t.status"
        " FROM recurring_series s JOIN account a ON a.id = s.account_id"
        " JOIN recurring_series t ON t.party_id = ? AND t.account_id = s.account_id AND t.direction = s.direction"
        " AND t.cadence = s.cadence AND t.expected_amount_paise = s.expected_amount_paise AND t.dropped_into_id IS NULL"
        " WHERE s.party_id = ? AND s.dropped_into_id IS NULL ORDER BY s.id", (target_id, source_id))]


def count_series(conn: sqlite3.Connection, party_id: int) -> int:
    return int(conn.execute("SELECT count(*) FROM recurring_series WHERE party_id = ? AND dropped_into_id IS NULL",
                            (party_id,)).fetchone()[0])


# What a merge moves, by the kind party_merge_item records: the table and column that hold the source, and the column
_MOVED = (
    ("alias", "party_alias", "party_id", "id"),
    ("payee_row", '"transaction"', "party_id", "id"),
    ("person_row", '"transaction"', "person_id", "id"),
    ("owner", "clue_owner", "owner_party_id", "alias_id"),
    ("series", "recurring_series", "party_id", "id"),
)


def keep_apart(conn: sqlite3.Connection, a: int, b: int) -> bool:
    """Remember that two payees are not one business. True when this is new; the order of the two does not matter."""
    low, high = min(a, b), max(a, b)
    return conn.execute("INSERT OR IGNORE INTO party_apart (low_id, high_id, created_at) VALUES (?, ?, ?)",
                        (low, high, utc_now())).rowcount == 1


def undo_keep_apart(conn: sqlite3.Connection, a: int, b: int) -> bool:
    """Take the answer back, so the pair can be offered again. True when there was one."""
    return conn.execute("DELETE FROM party_apart WHERE low_id = ? AND high_id = ?",
                        (min(a, b), max(a, b))).rowcount == 1


def are_apart(conn: sqlite3.Connection, a: int, b: int) -> bool:
    return conn.execute("SELECT 1 FROM party_apart WHERE low_id = ? AND high_id = ?",
                        (min(a, b), max(a, b))).fetchone() is not None


def apart_pairs(conn: sqlite3.Connection) -> set[tuple[int, int]]:
    """Every pair kept apart, as (lower id, higher id)."""
    return {(r[0], r[1]) for r in conn.execute("SELECT low_id, high_id FROM party_apart")}


def move_party(conn: sqlite3.Connection, source_id: int, target_id: int) -> int:
    """Point everything of the source at the target and write down what moved: aliases (kept as they are), rows as
    payee and as person (their sources stay, so a manual choice stays manual), the UPI IDs the source owns and
    recurring series. A series the target already has the same of is folded into it instead: its rows join the target's
    series and it stays, hidden, for Undo. Returns the merge's id. The caller then calls `mark_merged`."""
    merge_id = int(conn.execute("INSERT INTO party_merge (source_id, target_id, created_at) VALUES (?, ?, ?)",
                                (source_id, target_id, utc_now())).lastrowid or 0)
    for shared in shared_series(conn, source_id, target_id):
        conn.execute("UPDATE recurring_series_txn SET series_id = ? WHERE series_id = ?",
                     (shared.target_series_id, shared.source_series_id))
        conn.execute("UPDATE recurring_series SET dropped_into_id = ? WHERE id = ?",
                     (shared.target_series_id, shared.source_series_id))
    for kind, table, column, ref in _MOVED:
        conn.execute(f"INSERT INTO party_merge_item (merge_id, kind, ref_id) SELECT ?, ?, {ref} FROM {table}"
                     f" WHERE {column} = ?", (merge_id, kind, source_id))
        folded = " AND dropped_into_id IS NULL" if kind == "series" else ""
        conn.execute(f"UPDATE {table} SET {column} = ? WHERE {column} = ?{folded}", (target_id, source_id))
    return merge_id


def mark_merged(conn: sqlite3.Connection, source_id: int, target_id: int) -> None:
    """Hide the source: it stays, so the merge can be undone, but no list or lookup returns it any more."""
    conn.execute("UPDATE party SET merged_into_id = ? WHERE id = ?", (target_id, source_id))


@dataclass(frozen=True)
class Merge:
    id: int
    source_id: int
    target_id: int
    undone: bool
    source_kind: str
    source_name: str


def get_merge(conn: sqlite3.Connection, merge_id: int) -> Merge | None:
    r = conn.execute(
        "SELECT m.id, m.source_id, m.target_id, m.undone_at IS NOT NULL, p.kind, p.name FROM party_merge m"
        " JOIN party p ON p.id = m.source_id WHERE m.id = ?", (merge_id,)).fetchone()
    return None if r is None else Merge(r[0], r[1], r[2], bool(r[3]), r[4], r[5])


def has_later_merge(conn: sqlite3.Connection, party_id: int) -> bool:
    """True while `party_id` itself is merged into another party."""
    return conn.execute("SELECT 1 FROM party_merge WHERE source_id = ? AND undone_at IS NULL LIMIT 1",
                        (party_id,)).fetchone() is not None


_MOVED_BY_KIND = {kind: (table, column, ref) for kind, table, column, ref in _MOVED}


def _unfold(conn: sqlite3.Connection, merge: Merge, series_id: int) -> bool:
    """Bring back a series the merge folded into another: it leaves the hidden state and takes back the rows that came
    from the source payee. False when this series was not folded."""
    r = conn.execute("SELECT dropped_into_id FROM recurring_series WHERE id = ?", (series_id,)).fetchone()
    if r is None or r[0] is None:
        return False
    conn.execute("UPDATE recurring_series_txn SET series_id = ? WHERE series_id = ? AND transaction_id IN ("
                 " SELECT ref_id FROM party_merge_item WHERE merge_id = ? AND kind = 'payee_row')",
                 (series_id, r[0], merge.id))
    conn.execute("UPDATE recurring_series SET dropped_into_id = NULL WHERE id = ?", (series_id,))
    return True


def restore_moved(conn: sqlite3.Connection, merge: Merge) -> tuple[int, list[tuple[str, int]]]:
    """Move back what the merge moved and is still with the target. Returns how many went back and the (kind, id) of
    each thing that has changed since and so stays where it is. A thing that no longer exists is left out."""
    restored, kept = 0, []
    for kind, ref_id in conn.execute("SELECT kind, ref_id FROM party_merge_item WHERE merge_id = ? ORDER BY kind, ref_id",
                                     (merge.id,)).fetchall():
        table, column, ref = _MOVED_BY_KIND[kind]
        if kind == "series" and _unfold(conn, merge, ref_id):
            restored += 1
        elif conn.execute(f"UPDATE {table} SET {column} = ? WHERE {ref} = ? AND {column} = ?",
                        (merge.source_id, ref_id, merge.target_id)).rowcount:
            restored += 1
        elif conn.execute(f"SELECT 1 FROM {table} WHERE {ref} = ?", (ref_id,)).fetchone():
            kept.append((kind, ref_id))
    return restored, kept


def finish_merge(conn: sqlite3.Connection, merge: Merge) -> None:
    """Show the source again and keep the merge in the log as undone."""
    conn.execute("UPDATE party SET merged_into_id = NULL WHERE id = ?", (merge.source_id,))
    conn.execute("UPDATE party_merge SET undone_at = ? WHERE id = ?", (utc_now(), merge.id))


def parties_by_id(conn: sqlite3.Connection, party_ids: Sequence[int]) -> dict[int, Party]:
    """The parties among `party_ids` that exist and have not been merged away."""
    ids = sorted(set(party_ids))
    out: dict[int, Party] = {}
    for i in range(0, len(ids), 500):  # well under SQLite's variable limit
        part = ids[i:i + 500]
        marks = ", ".join("?" * len(part))
        for r in conn.execute(f"SELECT id, kind, name FROM party WHERE id IN ({marks}) AND merged_into_id IS NULL", part):
            out[r[0]] = Party(*r)
    return out


CHECKED_KEY = "people_offers_checked_at"  # app_setting holds whole numbers, so the time is kept as epoch seconds


def set_offers_checked(conn: sqlite3.Connection) -> str:
    """Note that the user just asked for matches, whether or not any were found. Returns the time, ISO 8601 UTC."""
    now = utc_now()
    conn.execute("INSERT INTO app_setting (key, value) VALUES (?, ?)"
                 " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (CHECKED_KEY, int(datetime.fromisoformat(now).timestamp())))
    return datetime.fromisoformat(now).astimezone(UTC).replace(microsecond=0).isoformat()


def offers_last_checked(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT value FROM app_setting WHERE key = ?", (CHECKED_KEY,)).fetchone()
    return None if row is None else datetime.fromtimestamp(row[0], UTC).isoformat()


@dataclass(frozen=True)
class RecentMerge:
    id: int  # the merge, for its Undo
    at: str
    source_name: str
    target_id: int
    names: int  # aliases moved
    rows: int  # rows moved by payee


def recent_merges(conn: sqlite3.Connection, limit: int) -> list[RecentMerge]:
    """The merges not undone, newest first."""
    return [RecentMerge(*r) for r in conn.execute(
        "SELECT m.id, m.created_at, s.name, m.target_id,"
        " (SELECT count(*) FROM party_merge_item i WHERE i.merge_id = m.id AND i.kind = 'alias'),"
        " (SELECT count(*) FROM party_merge_item i WHERE i.merge_id = m.id AND i.kind = 'payee_row')"
        " FROM party_merge m JOIN party s ON s.id = m.source_id WHERE m.undone_at IS NULL"
        " ORDER BY m.id DESC LIMIT ?", (limit,))]

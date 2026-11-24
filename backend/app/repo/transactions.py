"""Imports and their transactions: one confirmed import in, rows deduplicated per account."""

import sqlite3
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from app.dedupe import dedupe_key
from app.repo.db import require_paise, transaction, utc_now

ROW_FLAGS = ("balance-break", "long-narration", "header-text")  # what "transaction".flags may hold


@dataclass(frozen=True)
class NewImport:
    account_id: int
    bank: str  # profile name, or 'generic'
    bank_source: str  # detected | user
    bank_confidence: int | None
    file_name: str
    file_hash: str  # sha256 hex
    file_type: str  # pdf | xlsx | xls | csv
    balance_check: str = "not_run"  # pass | fail | not_run
    balance_breaks: int = 0
    # footer figures the bank printed; None when the statement has none
    footer_opening_paise: int | None = None
    footer_debits_paise: int | None = None
    footer_credits_paise: int | None = None
    footer_closing_paise: int | None = None
    footer_dr_count: int | None = None
    footer_cr_count: int | None = None
    file_size: int | None = None  # bytes of the stored original
    period_from: str | None = None  # ISO dates, both or neither
    period_to: str | None = None
    breaks_accepted: bool = False  # the user chose "Import anyway"; only with balance_check 'fail'


@dataclass(frozen=True)
class NewTxn:
    txn_date: str  # ISO date
    direction: str  # debit | credit
    amount_paise: int  # positive
    balance_paise: int | None  # running balance; None when the statement has none
    narration: str
    ref_no: str | None
    flags: tuple[str, ...] = ()  # from ROW_FLAGS
    channel: str | None = None  # read from the narration
    category_key: str | None = None
    category_source: str = "none"  # none | rule


@dataclass(frozen=True)
class ImportResult:
    import_id: int
    rows_new: int
    rows_duplicate: int


@dataclass(frozen=True)
class Transaction:
    id: int
    account_id: int
    txn_date: str
    direction: str
    amount_paise: int
    balance_paise: int | None
    narration: str
    ref_no: str | None
    channel: str | None
    party_id: int | None  # the payee: who the narration names
    category_key: str | None
    category_source: str  # none | rule | manual
    note: str | None = None  # the user's own text; rules never read it
    party_source: str | None = None  # auto: found from the narration
    person_id: int | None = None  # the person the money went to or came from, apart from the payee
    person_source: str | None = None  # manual | link; manual with no person_id means the user chose nobody
    flags: tuple[str, ...] = ()  # from ROW_FLAGS


_TXN = ("id, account_id, txn_date, direction, amount_paise, balance_paise, narration, ref_no, channel, party_id,"
        " category_key, category_source, note, party_source, person_id, person_source, flags")


def _txn(r: tuple[Any, ...]) -> Transaction:
    """A `_TXN` row; the last column is the stored comma-separated flags."""
    return Transaction(*r[:-1], flags=tuple(r[-1].split(",")) if r[-1] else ())


def _keys(account_id: int, rows: Sequence[NewTxn]) -> list[str]:
    """Dedupe key per row. Rows identical on date, amounts and balance (or narration without one) are
    numbered 0, 1, 2... in file order, so a repeated payment is kept and a re-import maps onto the same keys."""
    seen: dict[str, int] = {}
    keys: list[str] = []
    for r in rows:
        fields = {
            "txn_date": r.txn_date,
            "debit_paise": r.amount_paise if r.direction == "debit" else 0,
            "credit_paise": r.amount_paise if r.direction == "credit" else 0,
            "balance_paise": r.balance_paise,
            "description": r.narration,
        }
        base = dedupe_key({**fields, "_occ": 0}, account_id)
        occ = seen.get(base, 0)
        seen[base] = occ + 1
        keys.append(base if occ == 0 else dedupe_key({**fields, "_occ": occ}, account_id))
    return keys


def insert_import(conn: sqlite3.Connection, imp: NewImport, rows: Sequence[NewTxn]) -> ImportResult:
    """Record one import and its rows, all or nothing.

    `rows` must be oldest first (the importer reverses a descending statement). A row whose key the
    account already has is not stored again, but this import is still linked to the existing row, so a
    PDF and a spreadsheet of one period share their transactions.
    """
    for r in rows:
        require_paise(r.amount_paise, "amount")
        if r.balance_paise is not None:
            require_paise(r.balance_paise, "balance")
        if any(f not in ROW_FLAGS for f in r.flags) or len(set(r.flags)) != len(r.flags):
            raise ValueError(f"row flags must be distinct names from {ROW_FLAGS}")
    if any(a.txn_date > b.txn_date for a, b in zip(rows, rows[1:])):
        raise ValueError("rows must be oldest first")
    keys = _keys(imp.account_id, rows)
    now = utc_now()

    with transaction(conn):  # a savepoint when the caller already has a transaction open
        import_id = _insert_import_row(conn, imp, now)
        new = 0
        for r, key in zip(rows, keys):
            cur = conn.execute(
                'INSERT INTO "transaction" (account_id, txn_date, direction, amount_paise, balance_paise, narration,'
                " ref_no, flags, channel, category_key, category_source, dedupe_key, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (account_id, dedupe_key) DO NOTHING",
                (imp.account_id, r.txn_date, r.direction, r.amount_paise, r.balance_paise, r.narration, r.ref_no,
                 ",".join(r.flags) or None, r.channel, r.category_key, r.category_source, key, now),
            )
            new += cur.rowcount
            txn_id = conn.execute('SELECT id FROM "transaction" WHERE account_id = ? AND dedupe_key = ?',
                                  (imp.account_id, key)).fetchone()[0]
            conn.execute("INSERT INTO import_transaction (import_id, transaction_id) VALUES (?, ?)"
                         " ON CONFLICT DO NOTHING", (import_id, txn_id))
        conn.execute('UPDATE "import" SET rows_new = ?, rows_duplicate = ? WHERE id = ?',
                     (new, len(rows) - new, import_id))
    return ImportResult(import_id, new, len(rows) - new)


def _insert_import_row(conn: sqlite3.Connection, imp: NewImport, now: str) -> int:
    cur = conn.execute(
        'INSERT INTO "import" (account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type,'
        " rows_new, rows_duplicate, balance_check, balance_breaks, footer_opening_paise, footer_debits_paise,"
        " footer_credits_paise, footer_closing_paise, footer_dr_count, footer_cr_count, file_size, period_from,"
        " period_to, breaks_accepted, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
        (imp.account_id, imp.bank, imp.bank_source, imp.bank_confidence, imp.file_name, imp.file_hash,
         imp.file_type, imp.balance_check, imp.balance_breaks, imp.footer_opening_paise, imp.footer_debits_paise,
         imp.footer_credits_paise, imp.footer_closing_paise, imp.footer_dr_count, imp.footer_cr_count,
         imp.file_size, imp.period_from, imp.period_to, int(imp.breaks_accepted), now),
    )
    assert cur.lastrowid is not None
    return cur.lastrowid


@dataclass(frozen=True)
class ImportRef:
    id: int
    account_id: int
    created_at: str  # ISO 8601 UTC


_CHUNK = 500  # keys per query, well under SQLite's variable limit


def count_existing(conn: sqlite3.Connection, account_id: int, rows: Sequence[NewTxn]) -> int:
    """How many of `rows` (oldest first) the account already has: what an import of them would skip."""
    keys = _keys(account_id, rows)
    found = 0
    for i in range(0, len(keys), _CHUNK):
        part = keys[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        found += conn.execute(
            f'SELECT count(*) FROM "transaction" WHERE account_id = ? AND dedupe_key IN ({marks})',
            (account_id, *part)).fetchone()[0]
    return found


def active_imports_with_hash(conn: sqlite3.Connection, file_hash: str) -> list[ImportRef]:
    """Imports of exactly this file that have not been undone, newest first."""
    return [ImportRef(*r) for r in conn.execute(
        'SELECT id, account_id, created_at FROM "import" WHERE file_hash = ? AND status = \'active\''
        " ORDER BY created_at DESC, id DESC", (file_hash,))]


def transactions_after(conn: sqlite3.Connection, after_id: int, limit: int, up_to_id: int | None = None) -> list[Transaction]:
    """Up to `limit` rows by id, those above `after_id` (and, when given, no higher than `up_to_id`): a walk over the
    table that a stored cursor can resume."""
    rows = conn.execute(f'SELECT {_TXN} FROM "transaction" WHERE id > ? AND id <= ? ORDER BY id LIMIT ?',
                        (after_id, 2**62 if up_to_id is None else up_to_id, limit))
    return [_txn(r) for r in rows]


def count_after(conn: sqlite3.Connection, after_id: int) -> int:
    """How many rows have an id above `after_id`: those added since a walk was bounded."""
    return conn.execute('SELECT count(*) FROM "transaction" WHERE id > ?', (after_id,)).fetchone()[0]


def list_transactions(conn: sqlite3.Connection, account_id: int | None = None) -> list[Transaction]:
    """One account's rows, or every row when `account_id` is None."""
    if account_id is None:
        rows = conn.execute(f'SELECT {_TXN} FROM "transaction" ORDER BY account_id, txn_date, id')
    else:
        rows = conn.execute(f'SELECT {_TXN} FROM "transaction" WHERE account_id = ? ORDER BY txn_date, id',
                            (account_id,))
    return [_txn(r) for r in rows]


@dataclass(frozen=True)
class TxnFilter:
    account_id: int | None = None
    date_from: str | None = None  # ISO, inclusive
    date_to: str | None = None
    category_key: str | None = None
    uncategorised: bool | None = None  # True: no category yet; False: has one
    flagged: bool | None = None  # on the stored row flags
    transfer: str | None = None  # see TRANSFER_FILTERS: the row's live transfer link
    direction: str | None = None  # debit | credit
    kind: str | None = None  # see KINDS; the two key lists below say which categories each rule means
    party_id: int | None = None  # the payee on the row, not the person
    text: str | None = None  # words typed by the user; each must be in the payee, person, note or narration
    left_out_keys: tuple[str, ...] = ()  # categories the report totals leave out of spend
    invest_keys: tuple[str, ...] = ()  # investment categories
    involving_id: int | None = None  # a party named by the row as its payee or as its person, as the party's row count does


# spend and income: the rows the report totals count; invest: investment on either side; transfer: the rows the
# totals leave out; review: rows with no category, a flag, or only a suggested transfer, and no confirmed one.
KINDS = ("spend", "income", "invest", "transfer", "review")


# none: in no live link; not_confirmed: in none, or only a suggested one (what the report totals count)
TRANSFER_FILTERS = ("none", "suggested", "confirmed", "any", "not_confirmed")
# A live link holds a row; a rejected one does not.
_IN_LINK = ('EXISTS (SELECT 1 FROM transfer_link l WHERE l.status {status}'
            ' AND (l.debit_txn_id = "transaction".id OR l.credit_txn_id = "transaction".id))')


def _search_candidates(word: str) -> tuple[str, list[object]]:
    pattern = '%' + _like(word) + '%'
    # Names stay in party: a rename or merge need not rewrite every transaction's index.
    return ('SELECT rowid FROM transaction_search WHERE transaction_search MATCH ?'
            ' UNION ALL SELECT id FROM "transaction" WHERE party_id IN'
            " (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\')"
            ' UNION ALL SELECT id FROM "transaction" WHERE person_id IN'
            " (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\')",
            [_search_phrase(word), pattern, pattern])


def _where(f: TxnFilter, scan_words: frozenset[str] = frozenset()) -> tuple[str, list[object]]:
    """Fixed SQL fragments only; every value is a bound parameter."""
    terms: list[str] = []
    params: list[object] = []
    if f.account_id is not None:
        terms.append("account_id = ?")
        params.append(f.account_id)
    if f.party_id is not None:
        terms.append("party_id = ?")
        params.append(f.party_id)
    if f.involving_id is not None:
        terms.append("(party_id = ? OR person_id = ?)")
        params.extend([f.involving_id] * 2)
    for word in (f.text or "").split():
        pattern = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        if word not in scan_words and _search_phrase(word) is not None:
            candidates, args = _search_candidates(word)
            terms.append(f'id IN ({candidates})')
            params.extend(args)
        # FTS folds Unicode case; LIKE retains the existing literal, ASCII-case-insensitive semantics.
        terms.append("(narration LIKE ? ESCAPE '\\' OR note LIKE ? ESCAPE '\\'"
                     " OR party_id IN (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\')"
                     " OR person_id IN (SELECT id FROM party WHERE name LIKE ? ESCAPE '\\'))")
        params.extend([pattern] * 4)
    if f.date_from is not None:
        terms.append("txn_date >= ?")
        params.append(f.date_from)
    if f.date_to is not None:
        terms.append("txn_date <= ?")
        params.append(f.date_to)
    if f.category_key is not None:
        terms.append("category_key = ?")
        params.append(f.category_key)
    if f.uncategorised is not None:
        terms.append("category_source = 'none'" if f.uncategorised else "category_source <> 'none'")
    if f.flagged is not None:
        terms.append("flags IS NOT NULL" if f.flagged else "flags IS NULL")
    if f.direction is not None:
        if f.direction not in ("debit", "credit"):
            raise ValueError("direction must be debit or credit")
        terms.append("direction = ?")
        params.append(f.direction)
    if f.transfer is not None:
        if f.transfer not in TRANSFER_FILTERS:
            raise ValueError(f"transfer must be one of {TRANSFER_FILTERS}")
        live = _IN_LINK.format(status="IN ('suggested', 'confirmed')")
        if f.transfer == "any":
            terms.append(live)
        elif f.transfer == "none":
            terms.append("NOT " + live)
        elif f.transfer == "not_confirmed":
            terms.append("NOT " + _IN_LINK.format(status="= 'confirmed'"))
        else:
            terms.append(_IN_LINK.format(status="= ?"))
            params.append(f.transfer)
    if f.kind is not None:
        term, kind_params = _kind_term(f)
        terms.append(term)
        params.extend(kind_params)
    return (" WHERE " + " AND ".join(terms)) if terms else "", params


def _kind_term(f: TxnFilter) -> tuple[str, list[object]]:
    if f.kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    confirmed = _IN_LINK.format(status="= 'confirmed'")
    if f.kind == "review":
        suggested = _IN_LINK.format(status="= 'suggested'")
        return f"(NOT {confirmed} AND (category_source = 'none' OR flags IS NOT NULL OR {suggested}))", []

    def has(keys: tuple[str, ...]) -> str:
        return f"(category_key IS NOT NULL AND category_key IN ({', '.join('?' * len(keys))}))" if keys else "0"

    def lacks(keys: tuple[str, ...]) -> str:
        return f"(category_key IS NULL OR category_key NOT IN ({', '.join('?' * len(keys))}))" if keys else "1"

    left_out = f"({confirmed} OR {has(f.left_out_keys)})"
    if f.kind == "transfer":
        return left_out, [*f.left_out_keys]
    counted = f"NOT {left_out}"
    if f.kind == "invest":
        return f"({counted} AND {has(f.invest_keys)})", [*f.left_out_keys, *f.invest_keys]
    side = "debit" if f.kind == "spend" else "credit"
    return (f"(direction = '{side}' AND {counted} AND {lacks(f.invest_keys)})",
            [*f.left_out_keys, *f.invest_keys])


def query_transactions(conn: sqlite3.Connection, f: TxnFilter, limit: int, offset: int) -> tuple[list[Transaction], int, int]:
    """One page of the rows matching `f`, newest first, how many rows match in all, and their amounts added up
    (debits and credits alike, in paise). The count and the sum share one scan of the matching rows."""
    # Large IN lists force a sort for the page; a date-index scan wins for broad matches.
    # Bound the probe, including name matches, rather than counting the entire candidate set.
    scan_words: set[str] = set()
    for word in set((f.text or '').split()):
        if _search_phrase(word) is not None:
            candidates, args = _search_candidates(word)
            count = conn.execute(f'SELECT count(*) FROM ({candidates} LIMIT 4097)', args).fetchone()[0]
            if count > 4096:
                scan_words.add(word)
    where, params = _where(f, frozenset(scan_words))
    total, amount = conn.execute(
        f'SELECT count(*), COALESCE(SUM(amount_paise), 0) FROM "transaction"{where}', params).fetchone()
    rows = conn.execute(f'SELECT {_TXN} FROM "transaction"{where} ORDER BY txn_date DESC, id DESC LIMIT ? OFFSET ?',
                        (*params, limit, offset))
    return [_txn(r) for r in rows], total, amount


def link_candidates(conn: sqlite3.Connection, t: Transaction) -> list[Transaction]:
    """Rows a link by hand could pair `t` with: the opposite direction, the same amount, another account, and
    in no suggested or confirmed link."""
    rows = conn.execute(
        f'SELECT {_TXN} FROM "transaction" WHERE direction <> ? AND amount_paise = ? AND account_id <> ?'
        " AND NOT " + _IN_LINK.format(status="IN ('suggested', 'confirmed')") + " ORDER BY txn_date, id",
        (t.direction, t.amount_paise, t.account_id))
    return [_txn(r) for r in rows]


def get_transaction(conn: sqlite3.Connection, txn_id: int) -> Transaction | None:
    r = conn.execute(f'SELECT {_TXN} FROM "transaction" WHERE id = ?', (txn_id,)).fetchone()
    return None if r is None else _txn(r)


def get_transactions(conn: sqlite3.Connection, txn_ids: Sequence[int]) -> dict[int, Transaction]:
    """The rows among `txn_ids` that exist, by id."""
    ids = sorted(set(txn_ids))
    out: dict[int, Transaction] = {}
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        for r in conn.execute(f'SELECT {_TXN} FROM "transaction" WHERE id IN ({marks})', part):
            out[r[0]] = _txn(r)
    return out


def set_manual_category(conn: sqlite3.Connection, txn_id: int, category_key: str) -> bool:
    """The user's choice for one row, replacing a rule result or an earlier choice. False when no such row."""
    with transaction(conn):
        return conn.execute('UPDATE "transaction" SET category_key = ?, category_source = \'manual\' WHERE id = ?',
                            (category_key, txn_id)).rowcount == 1


def set_rule_category(conn: sqlite3.Connection, txn_id: int, channel: str | None, category_key: str | None,
                      category_source: str) -> bool:
    """Give a row the category the rules say, in place of the user's choice. False when the row is gone or was not chosen
    by hand, which is then left as it was."""
    if category_source == "manual":
        raise ValueError("set_rule_category writes rule results only")
    with transaction(conn):
        return conn.execute(
            'UPDATE "transaction" SET channel = ?, category_key = ?, category_source = ?'
            " WHERE id = ? AND category_source = 'manual'", (channel, category_key, category_source, txn_id)).rowcount == 1


class StaleRows(Exception):
    """Some rows to categorise were gone or had been categorised by hand meanwhile."""


def _update_many(conn: sqlite3.Connection, assign: str, args: tuple[Any, ...], guard: str, ids: Sequence[int]) -> int:
    changed = 0
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        changed += conn.execute(f'UPDATE "transaction" SET {assign} WHERE {guard} AND id IN ({marks})',
                                (*args, *part)).rowcount
    return changed


def _both_kinds(txn_ids: Sequence[int], hand_set_ids: Sequence[int]) -> tuple[list[int], list[int]]:
    free, hand = sorted(set(txn_ids)), sorted(set(hand_set_ids))
    if set(free) & set(hand):
        raise ValueError("a row is either set by hand or not, not both")
    return free, hand


def set_manual_category_many(conn: sqlite3.Connection, txn_ids: Sequence[int], category_key: str,
                             hand_set_ids: Sequence[int] = ()) -> int:
    """The user's choice for several rows, all or nothing. `txn_ids` are rows not categorised by hand: if any is
    one (or gone), nothing is written and StaleRows is raised. `hand_set_ids` are rows the user categorised by hand
    and now deliberately changes: each must still be one."""
    free, hand = _both_kinds(txn_ids, hand_set_ids)
    assign = "category_key = ?, category_source = 'manual'"
    with transaction(conn):
        changed = _update_many(conn, assign, (category_key,), _NOT_MANUAL["category"], free)
        changed += _update_many(conn, assign, (category_key,), _ONLY_MANUAL["category"], hand)
        if changed != len(free) + len(hand):
            raise StaleRows(f"{len(free) + len(hand) - changed} of {len(free) + len(hand)} rows could not be changed")
    return changed


@dataclass(frozen=True)
class Earlier:
    """What a row held before a bulk write: a category key (or a person id) and where it came from."""
    id: int
    value: str | int | None
    source: str | None


def category_before(conn: sqlite3.Connection, txn_ids: Sequence[int]) -> list[Earlier]:
    ids = sorted(set(txn_ids))
    out: list[Earlier] = []
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        rows = conn.execute('SELECT id, category_key, category_source FROM "transaction"'
                            f" WHERE id IN ({', '.join('?' * len(part))}) ORDER BY id", part)
        out += [Earlier(*r) for r in rows]
    return out


def person_before(conn: sqlite3.Connection, txn_ids: Sequence[int]) -> list[Earlier]:
    ids = sorted(set(txn_ids))
    out: list[Earlier] = []
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        rows = conn.execute('SELECT id, person_id, person_source FROM "transaction"'
                            f" WHERE id IN ({', '.join('?' * len(part))}) ORDER BY id", part)
        out += [Earlier(*r) for r in rows]
    return out


def restore_categories(conn: sqlite3.Connection, rows: Sequence[Earlier], applied: str) -> int:
    """Take a bulk category back: each row goes to what it held, only while it still holds `applied` by hand. A row
    changed since stays as it is. Returns how many were restored."""
    with transaction(conn):
        return sum(conn.execute(
            'UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?'
            " AND category_source = 'manual' AND category_key = ?", (r.value, r.source, r.id, applied)).rowcount
            for r in rows)


def restore_people(conn: sqlite3.Connection, rows: Sequence[Earlier], applied: int) -> int:
    """Take a bulk person back, the same way: only a row that still holds `applied` by hand is restored."""
    with transaction(conn):
        return sum(conn.execute(
            'UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?'
            " AND person_source = 'manual' AND person_id = ?", (r.value, r.source, r.id, applied)).rowcount
            for r in rows)


def set_note(conn: sqlite3.Connection, txn_id: int, note: str | None) -> bool:
    """The user's note on one row; None removes it. False when no such row."""
    with transaction(conn):
        return conn.execute('UPDATE "transaction" SET note = ? WHERE id = ?', (note, txn_id)).rowcount == 1


def set_manual_person(conn: sqlite3.Connection, txn_id: int, person_id: int | None) -> bool:
    """The user's person for one row; None means "nobody", which is still the user's choice. The payee is not
    touched. False when no such row."""
    with transaction(conn):
        return conn.execute('UPDATE "transaction" SET person_id = ?, person_source = \'manual\' WHERE id = ?',
                            (person_id, txn_id)).rowcount == 1


def set_manual_person_many(conn: sqlite3.Connection, txn_ids: Sequence[int], person_id: int,
                           hand_set_ids: Sequence[int] = ()) -> int:
    """The user's person for several rows, all or nothing. `txn_ids` are rows whose person was not chosen by hand:
    if any is one (or gone), nothing is written and StaleRows is raised. `hand_set_ids` are rows whose person the
    user chose and now deliberately changes: each must still be one."""
    free, hand = _both_kinds(txn_ids, hand_set_ids)
    assign = "person_id = ?, person_source = 'manual'"
    with transaction(conn):
        changed = _update_many(conn, assign, (person_id,), _NOT_MANUAL["person"], free)
        changed += _update_many(conn, assign, (person_id,), _ONLY_MANUAL["person"], hand)
        if changed != len(free) + len(hand):
            raise StaleRows(f"{len(free) + len(hand) - changed} of {len(free) + len(hand)} rows could not be changed")
    return changed


def hand_set_person_rows(conn: sqlite3.Connection) -> list[Transaction]:
    """Rows whose party the user chose and that is a person, oldest id first."""
    cols = ", ".join(f"t.{c.strip()}" for c in _TXN.split(","))
    rows = conn.execute(f'SELECT {cols} FROM "transaction" t JOIN party p ON p.id = t.party_id'
                        " WHERE t.party_source = 'manual' AND p.kind = 'person' ORDER BY t.id")
    return [_txn(r) for r in rows]


@dataclass(frozen=True)
class LinkRow:
    id: int
    payee_id: int
    payee_name: str
    txn_date: str
    direction: str
    amount_paise: int
    narration: str
    person_id: int | None
    person_name: str | None
    person_source: str | None  # manual | link; manual with no person means the user chose nobody


def link_rows(conn: sqlite3.Connection, payee_ids: Sequence[int]) -> list[LinkRow]:
    """The rows whose payee is one of `payee_ids`, newest first, each once, with the person they have now. A payee
    that does not exist has no rows."""
    ids = sorted(set(payee_ids))
    out: list[LinkRow] = []
    for i in range(0, len(ids), _CHUNK):
        part = ids[i:i + _CHUNK]
        marks = ", ".join("?" * len(part))
        out += [LinkRow(*r) for r in conn.execute(
            "SELECT t.id, t.party_id, p.name, t.txn_date, t.direction, t.amount_paise, t.narration, t.person_id,"
            ' pp.name, t.person_source FROM "transaction" t JOIN party p ON p.id = t.party_id'
            f" LEFT JOIN party pp ON pp.id = t.person_id WHERE t.party_id IN ({marks})", part)]
    return sorted(out, key=lambda r: (r.txn_date, r.id), reverse=True)


@dataclass(frozen=True)
class NameRow:
    id: int
    payee_id: int | None
    payee_name: str | None
    txn_date: str
    direction: str
    amount_paise: int
    narration: str


def narrations_of_person(conn: sqlite3.Connection, person_id: int) -> list[str]:
    """The narrations of the rows given to a person, each once."""
    return [r[0] for r in conn.execute('SELECT DISTINCT narration FROM "transaction" WHERE person_id = ?', (person_id,))]


def person_narrations(conn: sqlite3.Connection) -> list[tuple[int, str, int]]:
    """(person id, narration, how many rows) for every row given to a person, each pair once."""
    rows = conn.execute('SELECT person_id, narration, COUNT(*) FROM "transaction"'
                        " WHERE person_id IS NOT NULL GROUP BY person_id, narration")
    return [(r[0], r[1], r[2]) for r in rows]


def rows_of_payee_by_person(conn: sqlite3.Connection, party_id: int) -> dict[int, int]:
    """How many rows of this payee are given to each person."""
    rows = conn.execute('SELECT person_id, COUNT(*) FROM "transaction" WHERE party_id = ? AND person_id IS NOT NULL'
                        " GROUP BY person_id", (party_id,))
    return {r[0]: r[1] for r in rows}


def unassigned_rows_containing(conn: sqlite3.Connection, text: str) -> list[NameRow]:
    """Rows nobody has been given and whose person the user did not choose (not even "nobody"), whose narration
    contains `text` in any case. A coarse filter: the caller checks each row's parsed narration."""
    rows = conn.execute(
        "SELECT t.id, t.party_id, p.name, t.txn_date, t.direction, t.amount_paise, t.narration"
        ' FROM "transaction" t LEFT JOIN party p ON p.id = t.party_id'
        " WHERE t.person_id IS NULL AND t.person_source IS NULL AND upper(t.narration) LIKE ? ESCAPE '\\'",
        (f"%{_like(text.upper())}%",))
    return [NameRow(*r) for r in rows]


def rows_without_party(conn: sqlite3.Connection, import_id: int | None = None) -> list[Transaction]:
    """Rows the resolver has not given a payee yet, oldest id first; only the rows
    `import_id` carries when given. Ordered by id so a one-off pass and a fresh import see rows alike."""
    join = " JOIN import_transaction it ON it.transaction_id = t.id AND it.import_id = ?" if import_id is not None else ""
    cols = ", ".join(f"t.{c.strip()}" for c in _TXN.split(","))
    rows = conn.execute(f'SELECT {cols} FROM "transaction" t{join} WHERE t.party_source IS NULL ORDER BY t.id',
                        () if import_id is None else (import_id,))
    return [_txn(r) for r in rows]


def rows_without_person(conn: sqlite3.Connection, import_id: int) -> list[Transaction]:
    """The rows `import_id` carries that nobody has chosen or linked a person for, oldest id first."""
    cols = ", ".join(f"t.{c.strip()}" for c in _TXN.split(","))
    rows = conn.execute(f'SELECT {cols} FROM "transaction" t JOIN import_transaction it ON it.transaction_id = t.id'
                        " AND it.import_id = ? WHERE t.person_source IS NULL ORDER BY t.id", (import_id,))
    return [_txn(r) for r in rows]


def set_auto_party(conn: sqlite3.Connection, txn_id: int, party_id: int) -> bool:
    """The resolver's payee for one row. Only a row nobody has set: an earlier automatic one stays. False when
    the row was not changed."""
    return conn.execute('UPDATE "transaction" SET party_id = ?, party_source = \'auto\''
                        " WHERE id = ? AND party_source IS NULL", (party_id, txn_id)).rowcount == 1


def auto_rows_of_party(conn: sqlite3.Connection, party_id: int) -> list[Transaction]:
    """The rows whose payee is `party_id` only because the resolver found it, oldest id first."""
    cols = ", ".join(f"t.{c.strip()}" for c in _TXN.split(","))
    rows = conn.execute(f'SELECT {cols} FROM "transaction" t WHERE t.party_id = ? AND t.party_source = \'auto\''
                        " ORDER BY t.id", (party_id,))
    return [_txn(r) for r in rows]


def clear_auto_party(conn: sqlite3.Connection, txn_id: int) -> None:
    """Take back the resolver's payee for a row, and the person it linked from that payee, so the row is resolved
    afresh. Anything the user chose stays."""
    conn.execute('UPDATE "transaction" SET person_id = NULL, person_source = NULL'
                 " WHERE id = ? AND person_source = 'link' AND person_id = party_id", (txn_id,))
    conn.execute('UPDATE "transaction" SET party_id = NULL, party_source = NULL'
                 " WHERE id = ? AND party_source = 'auto'", (txn_id,))


def set_linked_person(conn: sqlite3.Connection, txn_id: int, person_id: int) -> bool:
    """A person from a confirmed link. Only a row nobody has chosen a person for: a manual choice (even
    "nobody") stays. False when the row was not changed."""
    return conn.execute('UPDATE "transaction" SET person_id = ?, person_source = \'link\''
                        " WHERE id = ? AND person_source IS NULL", (person_id, txn_id)).rowcount == 1


def link_person(conn: sqlite3.Connection, txn_id: int, person_id: int) -> bool:
    """A person from a save on the link screen. It replaces an earlier link but never a choice of the user's, even
    "nobody". False when the row was not changed."""
    return conn.execute("UPDATE \"transaction\" SET person_id = ?, person_source = 'link' WHERE id = ?"
                        " AND (person_source IS NULL OR person_source = 'link')", (person_id, txn_id)).rowcount == 1


def restore_linked_person(conn: sqlite3.Connection, txn_id: int, linked_to: int, previous: int | None) -> bool:
    """Take a link back: the row goes to `previous` (a link, or nobody when None) only while it still holds the link
    to `linked_to`. A row changed since stays as it is. False when it was not restored."""
    return conn.execute('UPDATE "transaction" SET person_id = ?, person_source = ? WHERE id = ?'
                        " AND person_id = ? AND person_source = 'link'",
                        (previous, None if previous is None else "link", txn_id, linked_to)).rowcount == 1


def _like(text: str) -> str:
    """`text` as a literal inside a LIKE pattern (ESCAPE '\\')."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _search_phrase(text: str) -> str | None:
    """A literal trigram phrase, or None when the index cannot narrow this substring."""
    if len(text) < 3 or "\x00" in text:
        return None
    return '"' + text.replace('"', '""') + '"'


# What a row must not have been given by hand to be offered again: its category, or its person.
_NOT_MANUAL = {"category": "category_source <> 'manual'",
               "person": "(person_source IS NULL OR person_source <> 'manual')"}
_ONLY_MANUAL = {"category": "category_source = 'manual'", "person": "person_source = 'manual'"}


def narration_contains(conn: sqlite3.Connection, text: str, unset: str = "category",
                       include_manual: bool = False) -> list[Transaction]:
    """Rows whose `unset` (category or person) was not set by hand (or, with `include_manual`, any) and whose
    narration contains `text`, any case, newest first. A coarse filter: the caller checks each row's parsed narration."""
    term, params = "", []
    if (match := _search_phrase(text.upper())) is not None:
        term = ' AND id IN (SELECT rowid FROM transaction_search WHERE transaction_search MATCH ?)'
        params.append('narration : ' + match)
    params.append(f"%{_like(text.upper())}%")
    rows = conn.execute(
        f'SELECT {_TXN} FROM "transaction" WHERE {"1" if include_manual else _NOT_MANUAL[unset]}'
        + term + " AND upper(narration) LIKE ? ESCAPE '\\' ORDER BY txn_date DESC, id DESC", params)
    return [_txn(r) for r in rows]


def narrations_without_person(conn: sqlite3.Connection, text: str) -> Iterator[tuple[int, str]]:
    """(id, narration) of the rows nobody has given a person, whose narration contains `text` (any case). One pass
    over the table for however many things the caller then looks for in the narrations it gets back."""
    yield from conn.execute('SELECT id, narration FROM "transaction" WHERE person_source IS NULL'
                            " AND upper(narration) LIKE ? ESCAPE '\\'", (f"%{_like(text.upper())}%",))


@dataclass(frozen=True)
class CategoryUpdate:
    txn_id: int
    channel: str | None
    category_key: str | None
    category_source: str  # none | rule; manual edits have their own path


def set_categories(conn: sqlite3.Connection, updates: Sequence[CategoryUpdate]) -> None:
    """Apply rule results, all or nothing. A row categorised by hand keeps its category; its channel,
    which is read from the narration and not a choice, is still updated."""
    if any(u.category_source == "manual" for u in updates):
        raise ValueError("set_categories writes rule results only, never a manual category")
    with transaction(conn):
        conn.executemany(
            'UPDATE "transaction" SET channel = ?,'
            " category_key = CASE WHEN category_source = 'manual' THEN category_key ELSE ? END,"
            " category_source = CASE WHEN category_source = 'manual' THEN category_source ELSE ? END"
            " WHERE id = ?",
            [(u.channel, u.category_key, u.category_source, u.txn_id) for u in updates],
        )


@dataclass(frozen=True)
class RuleMove:
    """A rules run's change to one row: from the category and source the run saw to the one it wants."""
    txn_id: int
    expect_key: str | None
    expect_source: str  # none | rule
    key: str | None
    source: str  # none | rule


def move_rule_categories(conn: sqlite3.Connection, moves: Sequence[RuleMove]) -> set[int]:
    """Write rule results, all or nothing, each only while its row still holds what the run saw. A row set by hand never
    matches (no move names the manual source), so it keeps its category; so does a row that changed since. Returns the
    ids that were written."""
    if any("manual" in (m.expect_source, m.source) for m in moves):
        raise ValueError("a rules run reads and writes rule results only, never a manual category")
    written: set[int] = set()
    with transaction(conn):
        for m in moves:
            if conn.execute(
                'UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?'
                " AND category_source = ? AND category_key IS ?",
                (m.key, m.source, m.txn_id, m.expect_source, m.expect_key)).rowcount:
                written.add(m.txn_id)
    return written

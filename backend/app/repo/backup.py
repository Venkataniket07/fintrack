"""Reading everything for a backup or an export: every row with its names, a copy of the database, and
the stored files it expects; and every table whole for the JSON export, and the load of that
export into an empty database. Only `load_rows` and `clear_seed` write."""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ExportRow:
    id: int
    account: str  # the account's name
    txn_date: str
    direction: str  # debit | credit
    amount_paise: int
    balance_paise: int | None
    narration: str
    ref_no: str | None
    channel: str | None
    category_key: str | None
    category_source: str  # none | rule | manual
    party: str | None  # the party's name
    note: str | None
    flags: tuple[str, ...]
    transfer: str | None  # suggested | confirmed: the row's live transfer link; None when it has none


def export_rows(conn: sqlite3.Connection) -> Iterator[ExportRow]:
    """Every row, by account then date, with its account, party and live transfer link."""
    cur = conn.execute(
        'SELECT t.id, a.name, t.txn_date, t.direction, t.amount_paise, t.balance_paise, t.narration, t.ref_no,'
        " t.channel, t.category_key, t.category_source, p.name, t.note, t.flags,"
        " COALESCE(ld.status, lc.status)"
        ' FROM "transaction" t JOIN account a ON a.id = t.account_id LEFT JOIN party p ON p.id = t.party_id'
        " LEFT JOIN transfer_link ld ON ld.debit_txn_id = t.id AND ld.status IN ('suggested', 'confirmed')"
        " LEFT JOIN transfer_link lc ON lc.credit_txn_id = t.id AND lc.status IN ('suggested', 'confirmed')"
        " ORDER BY t.account_id, t.txn_date, t.id")
    for r in cur:
        yield ExportRow(*r[:13], flags=tuple(r[13].split(",")) if r[13] else (), transfer=r[14])


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def copy_database(conn: sqlite3.Connection, dest: Path) -> None:
    """A consistent copy of the whole database in one file (SQLite's backup API, which also takes what is
    still in the WAL). Never overwrites: FileExistsError."""
    if dest.exists():
        raise FileExistsError(str(dest))
    out = sqlite3.connect(dest)
    try:
        conn.backup(out)
        out.execute("PRAGMA journal_mode = DELETE")  # no -wal or -shm file beside the copy
    finally:
        out.close()


def stored_hashes(conn: sqlite3.Connection) -> list[str]:
    """The files the imports say are kept: every import's file the user has not deleted, undone imports
    included (they keep their file)."""
    rows = conn.execute('SELECT DISTINCT file_hash FROM "import" WHERE file_deleted_at IS NULL ORDER BY file_hash')
    return [r[0] for r in rows]


# Every table the export carries, each after the tables it points to, so a load can fill them in this order.
EXPORT_TABLES = ("party", "party_alias", "account", "import", "transaction", "import_transaction",
                 "transfer_link", "recurring_series", "recurring_series_txn", "account_snapshot", "review_label",
                 "link_save", "clue_owner", "link_save_row", "clue_owner_prev", "party_merge", "party_merge_item", "party_apart",
                 "ruleset", "ruleset_category", "ruleset_rule", "rule_run", "rule_run_change")
# Left out on purpose: the password hash, the logins and the session limits stay with the database they belong to;
# transfer_check is never written, so it has nothing to carry; the job queue is the app's running state, not your data.
NOT_EXPORTED = ("app_auth", "session", "app_setting", "transfer_check", "job", "job_event", "schedule")

Cell = int | str | None


def table_names(conn: sqlite3.Connection) -> list[str]:
    """Application tables only; derived virtual indexes and their shadow tables maintain themselves."""
    return [r[0] for r in conn.execute("SELECT name FROM pragma_table_list WHERE schema = 'main' AND type = 'table' "
                                       "AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def table_columns(conn: sqlite3.Connection, table: str) -> list[str]:
    """The table's columns in order, read from the database so a migration's new column is carried too."""
    if table not in EXPORT_TABLES:
        raise ValueError(f"not an exported table: {table}")
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]  # `table` was checked above


def dump_table(conn: sqlite3.Connection, table: str) -> Iterator[tuple[Cell, ...]]:
    """Every row of `table`, columns in `table_columns` order, by its leading key columns."""
    cols = ", ".join(f'"{c}"' for c in table_columns(conn, table))
    yield from conn.execute(f'SELECT {cols} FROM "{table}" ORDER BY 1, 2')


def is_blank(conn: sqlite3.Connection) -> bool:
    """True for a database that holds no data: every exported table is empty, except the one `self` party
    that a new database starts with."""
    for table in EXPORT_TABLES:
        if table != "party" and conn.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone():
            return False
    return conn.execute("SELECT count(*) FROM party").fetchone()[0] == self_party_count(conn)


def clear_seed(conn: sqlite3.Connection) -> None:
    """Remove the `self` party a new database starts with; the export brings its own, under its own id."""
    conn.execute("DELETE FROM party")


def load_rows(conn: sqlite3.Connection, table: str, columns: list[str], rows: list[list[Cell]]) -> None:
    """Insert exported rows with their ids. The caller holds the transaction. Refuses an export whose columns
    are not this database's, or a value that is not an integer, text or null; a row the schema rejects
    raises ValueError naming the table."""
    if columns != table_columns(conn, table):
        raise ValueError(f"{table}: the export's columns are not this database's")
    names = ", ".join(f'"{c}"' for c in columns)  # equal to the database's own columns, checked above
    sql = f'INSERT INTO "{table}" ({names}) VALUES ({", ".join("?" * len(columns))})'
    for row in rows:
        if not isinstance(row, list) or len(row) != len(columns) or any(type(v) not in (int, str, type(None)) for v in row):
            raise ValueError(f"{table}: a row is not {len(columns)} integers, text or nulls")
        try:
            conn.execute(sql, row)
        except (sqlite3.IntegrityError, OverflowError) as e:
            raise ValueError(f"{table}: a row was refused ({e})") from e


def defer_foreign_keys(conn: sqlite3.Connection) -> None:
    """Check foreign keys when the transaction ends, not row by row (an account can point at a later one)."""
    conn.execute("PRAGMA defer_foreign_keys = ON")


def foreign_key_problems(conn: sqlite3.Connection) -> list[str]:
    """One text per row that points at a row that is not there; empty when the data holds together."""
    return [f"{table} row {rowid} points to a missing row in {parent}"
            for table, rowid, parent, _ in conn.execute("PRAGMA foreign_key_check")]


def self_party_count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM party WHERE kind = 'self'").fetchone()[0]

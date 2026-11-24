"""The CSV export and the full backup, and the JSON export and its load. Writers
take a file the caller names and never overwrite one. Amounts are plain rupees built from integer paise, so
the CSV adds up to the database; the JSON keeps paise and every id as they are stored."""

import csv
import json
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app import backup_crypt, config, storage
from app.money import plain
from app.repo import backup as repo
from app.repo.db import Connection, transaction, utc_now
from app.services import active_rules

CSV_COLUMNS = ("Id", "Date", "Account", "Narration", "Reference", "Debit", "Credit", "Balance", "Channel",
               "Category", "Category set by", "Person", "Note", "Flags", "Transfer")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
EXPORT_FORMAT = "fintrack-export"
EXPORT_VERSION = 1


@dataclass(frozen=True)
class CsvSummary:
    rows: int
    debit_paise: int
    credit_paise: int


@dataclass(frozen=True)
class BackupSummary:
    transactions: int
    files: int  # statement files in the backup
    missing: tuple[str, ...]  # hashes the database expects (not deleted by the user) that the disk lacks


class ExportError(ValueError):
    """An export that cannot be written or loaded; the message is for the user."""


@dataclass(frozen=True)
class JsonSummary:
    tables: dict[str, int]  # rows per table

    @property
    def rows(self) -> int:
        return sum(self.tables.values())


def _staging_root() -> Path:
    config.STAGING_DIR.mkdir(parents=True, exist_ok=True)
    return config.STAGING_DIR


def new_staging() -> Path:
    """A private folder to build one download in. It lives with the app's data, not in the shared temp folder, and
    `sweep_staging` empties them at startup, so a download cut short by a crash leaves nothing behind."""
    return Path(tempfile.mkdtemp(dir=_staging_root()))


def sweep_staging() -> int:
    """Remove what a download left in the staging folder; only the one process serving the database calls it."""
    if not config.STAGING_DIR.is_dir():
        return 0
    left = list(config.STAGING_DIR.iterdir())
    for p in left:
        shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)
    return len(left)


def _text(value: str | None) -> str:
    """A text cell. One a spreadsheet would run as a formula gets a leading quote, so a narration cannot."""
    if not value:
        return ""
    return "'" + value if value.startswith(_FORMULA_START) else value


def write_csv(conn: Connection, dest: Path) -> CsvSummary:
    """Every transaction as UTF-8 with a byte-order mark (a spreadsheet needs it to read the text right)."""
    if dest.exists():
        raise FileExistsError(str(dest))
    categories = active_rules.categories(conn)
    rows = debit = credit = 0
    with open(dest, "w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(CSV_COLUMNS)
        for r in repo.export_rows(conn):
            category = categories.get(r.category_key) if r.category_key else None
            is_debit = r.direction == "debit"
            out.writerow([
                r.id, r.txn_date, _text(r.account), _text(r.narration), _text(r.ref_no),
                plain(r.amount_paise) if is_debit else "", "" if is_debit else plain(r.amount_paise),
                "" if r.balance_paise is None else plain(r.balance_paise), r.channel or "",
                (category.label if category else r.category_key) or "",
                r.category_source if r.category_key else "", _text(r.party), _text(r.note),
                ",".join(r.flags), r.transfer or "",
            ])
            rows += 1
            if is_debit:
                debit += r.amount_paise
            else:
                credit += r.amount_paise
    return CsvSummary(rows, debit, credit)


@storage.access()
def write_backup(conn: Connection, dest: Path) -> BackupSummary:
    """A zip with the database (`fintrack.db`), every stored statement file (`uploads/<sha256>`), the CSV
    and `backup.json`. The database holds the password hash, so keep the zip as private as the database."""
    if dest.exists():
        raise FileExistsError(str(dest))
    files = storage.names()
    have = set(files)
    missing = tuple(h for h in repo.stored_hashes(conn) if h not in have)
    with tempfile.TemporaryDirectory(dir=_staging_root()) as work:
        db_copy, csv_copy = Path(work) / "fintrack.db", Path(work) / "transactions.csv"
        repo.copy_database(conn, db_copy)
        summary = write_csv(conn, csv_copy)
        info = {"created_at": utc_now(), "schema_version": repo.schema_version(conn),
                "transactions": summary.rows, "files": len(files), "missing_files": list(missing)}
        try:
            with zipfile.ZipFile(dest, "x", zipfile.ZIP_DEFLATED) as z:
                z.write(db_copy, "fintrack.db")
                z.write(csv_copy, "transactions.csv")
                for name in files:
                    z.write(storage.path_of(name), f"uploads/{name}")
                z.writestr("backup.json", json.dumps(info, indent=2))
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
    return BackupSummary(summary.rows, len(files), missing)


def write_sealed_backup(conn: Connection, dest: Path, passphrase: str) -> BackupSummary:
    """The backup zip sealed with `passphrase` (app/backup_crypt.py). The plain zip exists only in the staging folder,
    and only while it is sealed."""
    backup_crypt.check_passphrase(passphrase)  # before the zip is built
    if dest.exists():
        raise FileExistsError(str(dest))
    with tempfile.TemporaryDirectory(dir=_staging_root()) as work:
        plain = Path(work) / "backup.zip"
        summary = write_backup(conn, plain)
        backup_crypt.seal(plain, dest, passphrase)
    return summary


def write_json(conn: Connection, dest: Path) -> JsonSummary:
    """Every table whole, with ids, as one JSON file (columns once per table, then a list of rows). Read in
    one transaction, so the tables agree with each other. The password hash and logins are not in it."""
    if dest.exists():
        raise FileExistsError(str(dest))
    counts: dict[str, int] = {}
    try:
        with open(dest, "x", encoding="utf-8") as f, transaction(conn):
            head = {"format": EXPORT_FORMAT, "format_version": EXPORT_VERSION,
                    "schema_version": repo.schema_version(conn), "created_at": utc_now()}
            f.write(json.dumps(head)[:-1] + ', "tables": {')  # the header's object, left open for the tables
            for i, table in enumerate(repo.EXPORT_TABLES):
                f.write(f'{", " if i else ""}{json.dumps(table)}: {{"columns": '
                        f'{json.dumps(repo.table_columns(conn, table))}, "rows": [')
                n = 0
                for row in repo.dump_table(conn, table):
                    f.write(("," if n else "") + "\n" + json.dumps(row))
                    n += 1
                f.write("]}")
                counts[table] = n
            f.write("}}\n")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return JsonSummary(counts)


def _read_export(src: Path) -> tuple[int, dict[str, Any]]:
    """The export's schema version and tables, after checking it is a FinTrack export this app reads."""
    try:
        data = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ExportError(f"{src.name} is not a readable export file ({e.__class__.__name__})") from e
    if not isinstance(data, dict) or data.get("format") != EXPORT_FORMAT:
        raise ExportError(f"{src.name} is not a FinTrack export")
    if data.get("format_version") != EXPORT_VERSION:
        raise ExportError(f"export format {data.get('format_version')} is not one this app reads ({EXPORT_VERSION})")
    tables = data.get("tables")
    if not isinstance(tables, dict) or set(tables) != set(repo.EXPORT_TABLES):
        raise ExportError("the export does not hold the tables this app expects")
    for name, body in tables.items():
        if not isinstance(body, dict) or not isinstance(body.get("columns"), list) or not isinstance(body.get("rows"), list):
            raise ExportError(f"table {name} in the export is malformed")
    version = data.get("schema_version")
    if type(version) is not int:
        raise ExportError("the export does not say which schema it is of")
    return version, tables


def load_json(conn: Connection, src: Path) -> JsonSummary:
    """Fill an empty database from an export, ids and all. All or nothing: any problem leaves the database as
    it was. Refused when the database already holds data, or the export is of another schema version."""
    version, tables = _read_export(src)
    if version != repo.schema_version(conn):
        raise ExportError(f"the export is of schema {version}; this database is schema {repo.schema_version(conn)}. "
                          "Load it with the app version that wrote it")
    if not repo.is_blank(conn):
        raise ExportError("the database already holds data; load an export into a new, empty database")
    counts: dict[str, int] = {}
    try:
        with transaction(conn):
            repo.defer_foreign_keys(conn)
            repo.clear_seed(conn)
            for table in repo.EXPORT_TABLES:
                body = tables[table]
                repo.load_rows(conn, table, body["columns"], body["rows"])
                counts[table] = len(body["rows"])
            problems = repo.foreign_key_problems(conn)
            if problems:
                raise ExportError(problems[0] + (f" (and {len(problems) - 1} more)" if len(problems) > 1 else ""))
            if repo.self_party_count(conn) != 1:
                raise ExportError("the export must hold exactly one 'self' party")
    except ExportError:
        raise
    except ValueError as e:  # a row or column the repo refused
        raise ExportError(str(e)) from e
    return JsonSummary(counts)

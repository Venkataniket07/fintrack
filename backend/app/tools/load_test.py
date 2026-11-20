"""Time FinTrack on a large synthetic database. Invented data only.

    python -m app.tools.load_test [--accounts 10] [--rows 50000] [--people 30] [--series 300]
                                  [--migration FILE] [--export] [--load] [--keep]

Builds a scratch database in a new temporary folder (never the app's own database or uploads), imports one
generated HDFC-style spreadsheet per account through the real preview and commit code, including the
after-import steps, gives the rows of the busiest payees to `--people` people through the link code, then times
the reads the screens make: the transaction list, the dashboard summary, People & payees, Recurring, the sidebar's
`/api/waiting` counts, the link screen and a link save (the mean of the calls made). Every payee has a distinct name
once cleaned. `--series` is how many payees are paid every month, so how many recurring series there are.
`--migration FILE` applies that SQL file, as the next migration, to a copy of the finished database (best of 3
copies) and times it with the copy the app makes before migrating; "open the database" is the time to open it with nothing to apply.
`--rows` is per account and at most the import limit (50,000), so the default of 10
accounts x 50,000 rows is 500,000 rows and takes about 15 minutes. `--export` also times the JSON export;
`--load` also loads it into a second scratch database and reports Python's peak memory (slow). The folder is
removed afterwards unless `--keep`.
"""
import argparse
import io
import random
import shutil
import tempfile
import time
import tracemalloc
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import NamedTuple

from openpyxl import Workbook

from .. import config
from ..repo import backup as backup_repo
from ..repo import parties as party_repo
from ..repo.db import MIGRATIONS, Connection, connect, latest_version, migrations
from ..repo.transactions import TxnFilter
from ..services import (accounts, backup, counterparties, hooks, imports, links, parties, people, preview, recurring, reports,
                        transactions, transfers, waiting)

HEAD = ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]
OPENING = 100_000_000  # paise, so no running balance goes negative
PAYEES = 3000
MONTHLY = 300  # payees paid the same amount on the same day every month
PEOPLE = 30
MAX_PEOPLE = 300
PEOPLE_PAYEES = 5  # payees whose rows each person is given
_FIRST = ("amber birch cedar dune ember fern glade harbor indigo jade kite lotus maple noble olive pearl quartz raven "
          "sable tulip umber velvet willow yarrow zephyr azure brook coral delta eagle frost garnet hazel iris juniper "
          "lagoon meadow nectar orchid pebble quill ridge summit thistle upland valley wren aspen basil cobalt dawn "
          "elm flint grove heron ivory jasper larch moss north").split()
_SECOND = ("traders mart store foods works cafe labs studio sweets tailors motors books cycles fabrics dairy bakery "
           "travels optics pharma hardware stationers jewellers florists tyres paints mobiles gadgets spices textiles "
           "electricals laundry salon garage kitchen nursery press print repairs supplies agency clinic tutors gym "
           "courier cinema bookshop toys cookware grocers decor furnishings plumbing glass tiles lighting pets").split()
Hook = Callable[[Connection, int], bool]
HOOKS: dict[str, Hook] = {"counterparties": counterparties.after_import, "transfers": transfers.after_import,
                          "recurring": recurring.after_import,
                          "links": links.after_import}  # the steps that run after every commit


class Line(NamedTuple):
    day: date
    narration: str
    debit: int
    credit: int
    ref: str


@dataclass
class ImportTiming:
    account: int
    rows: int
    preview: float = 0.0
    commit: float = 0.0
    hooks: dict[str, float] = field(default_factory=dict)  # seconds inside commit


@dataclass
class Timing:
    group: str
    label: str
    seconds: float
    count: int | None = None  # rows or items the call returned


@dataclass
class Report:
    rows: int
    db_bytes: int
    imports: list[ImportTiming]
    reads: list[Timing]
    export_bytes: int | None = None
    load_seconds: float | None = None
    load_peak_bytes: int | None = None


def payee_names() -> list[str]:
    """Distinct invented two-word names, upper case, letters only: digits would be cleaned away and every payee
    would become one. The first PAYEES are payees and the rest are for people."""
    return [f"{a} {b}".upper() for b in _SECOND for a in _FIRST]


def synthetic(accounts_: int, per: int, seed: int = 7, monthly: int = MONTHLY) -> list[list[Line]]:
    """`per` lines for each account, oldest first: shop and UPI payments, refunds, ATM, salary, interest, a monthly
    payment to `monthly` payees, and own transfers (a debit in one account, the same credit in another)."""
    rng = random.Random(seed)
    names = payee_names()[:PAYEES]
    monthly_payees = {n: (rng.randint(1, 28), rng.randint(10_000, 400_000)) for n in range(monthly)}
    rows: list[list[Line]] = [[] for _ in range(accounts_)]
    day, seq = date(2019, 1, 1), 0
    while min(len(r) for r in rows) < per:
        for a in range(accounts_):
            if len(rows[a]) >= per:
                continue
            for _ in range(rng.randint(8, 24)):
                seq += 1
                ref, k = f"{seq:016d}", rng.random()
                name = names[rng.randrange(PAYEES)]
                if k < 0.70:
                    line = Line(day, f"UPI-{name}-{name.replace(' ', '')}@OKAXIS-YESB0YBLUPI-{seq:012d}-PAYMENT FROM PHONE",
                                rng.randint(2_000, 300_000), 0, ref)
                elif k < 0.80:
                    line = Line(day, f"UPI-{name}-{name.replace(' ', '')}@OKAXIS-YESB0YBLUPI-{seq:012d}-REFUND", 0,
                                rng.randint(2_000, 100_000), ref)
                elif k < 0.85:
                    line = Line(day, f"ATW-{seq:06d}-TEST BRANCH ATM CASH WITHDRAWAL", rng.randint(1, 20) * 50_000, 0, ref)
                elif k < 0.90:
                    line = Line(day, f"NEFT CR-ACME{seq:07d}-ACME CORP LTD-TEST USER ONE-SALARY", 0,
                                rng.randint(1, 50) * 100_000, ref)
                elif k < 0.95:
                    line = Line(day, f"IMPS-{seq:012d}-{names[rng.randrange(PAYEES)]}-PAYMENT", rng.randint(5_000, 900_000), 0, ref)
                else:
                    line = Line(day, f"INT.PD:{seq}", 0, rng.randint(100, 5_000), ref)
                rows[a].append(line)
            for n, (due_day, amount) in monthly_payees.items():
                if day.day == due_day and n % accounts_ == a:
                    rows[a].append(Line(day, f"ACH D- {names[n]}-EMI {n:04d}", amount, 0, f"{seq:016d}"))
        if accounts_ > 1 and rng.random() < 0.3:
            a, b = rng.sample(range(accounts_), 2)
            amount = rng.randint(1, 200) * 10_000
            seq += 1
            rows[a].append(Line(day, f"IMPS-{seq:012d}-TEST USER ONE-INDB-XXXXXXX1234-SELF TRANSFER", amount, 0, f"{seq:016d}"))
            rows[b].append(Line(day, f"IMPS CR-{seq:012d}-TEST USER ONE-SELF TRANSFER", 0, amount, f"{seq + 1:016d}"))
        day += timedelta(days=1)
    return [r[:per] for r in rows]


def statement(number: int, lines: Sequence[Line]) -> bytes:
    """One account's lines as an HDFC-style spreadsheet with a true running balance."""
    wb = Workbook(write_only=True)
    ws = wb.create_sheet()
    for head in (["HDFC BANK LIMITED"], ["Statement of account"], [f"Account No : 5010000000{number:04d}  IFSC: HDFC0000001"], []):
        ws.append(head)
    ws.append(HEAD)
    balance = OPENING
    for ln in lines:
        balance += ln.credit - ln.debit
        text = ln.day.strftime("%d/%m/%y")
        ws.append([text, ln.narration, ln.ref, text, ln.debit / 100 if ln.debit else None,
                   ln.credit / 100 if ln.credit else None, balance / 100])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _timed(fn: Callable[[], object]) -> tuple[float, object]:
    start = time.perf_counter()
    out = fn()
    return time.perf_counter() - start, out


def _import_all(conn: Connection, data: list[list[Line]], log: Callable[[str], None]) -> list[ImportTiming]:
    done: list[ImportTiming] = []
    spent: dict[str, float] = {}

    def timed(name: str, hook: Hook) -> Hook:
        def run(c: Connection, import_id: int) -> bool:
            start = time.perf_counter()
            done = hook(c, import_id)
            spent[name] = spent.get(name, 0.0) + time.perf_counter() - start
            return done
        return run

    hooks.install()
    saved = list(imports.POST_IMPORT_HOOKS)
    names = {h: n for n, h in HOOKS.items()}
    imports.POST_IMPORT_HOOKS[:] = [timed(names.get(h, h.__name__), h) for h in saved]  # the app's own order
    try:
        for n, lines in enumerate(data, 1):
            t = ImportTiming(n, len(lines))
            blob = statement(n, lines)
            t.preview, p = _timed(lambda: preview.preview_file(conn, f"load-{n}.xlsx", blob, None, None))
            assert isinstance(p, preview.Preview)
            if p.balance.status != "pass":
                raise RuntimeError(f"the generated statement {n} fails its own balance check")
            spent.clear()
            request = imports.CommitRequest(p.token, new_account=imports.NewAccountRequest("savings", f"Load test {n}"))
            t.commit, _ = _timed(lambda: imports.commit(conn, request))
            t.hooks = dict(spent)
            preview.forget_all()
            done.append(t)
            log(f"import {n}/{len(data)}: {t.rows} rows, preview {t.preview:.1f}s, commit {t.commit:.1f}s "
                f"(after-import steps: " + ", ".join(f"{k} {v:.1f}s" for k, v in t.hooks.items()) + ")")
    finally:
        imports.POST_IMPORT_HOOKS[:] = saved
    return done


def _give_to_people(conn: Connection, count: int, log: Callable[[str], None]) -> list[Timing]:
    """Give the rows of the busiest payees, PEOPLE_PAYEES for each person, to `count` invented people by the link
    screen's own calls. The two timings are the mean of those calls."""
    busiest = sorted((p for p in party_repo.party_stats(conn, "merchant") if p.count), key=lambda p: (-p.count, p.id))
    pool = payee_names()[PAYEES:]
    screens: list[float] = []
    saves: list[float] = []
    rows = 0
    for i in range(count):
        chosen = [p.id for p in busiest[i * PEOPLE_PAYEES:(i + 1) * PEOPLE_PAYEES]]
        if not chosen:
            break
        person, _ = people.add(conn, pool[i].title())
        seconds, ticks = _timed(lambda: people.rows_to_tick(conn, chosen))
        assert isinstance(ticks, list)
        screens.append(seconds)
        ids = [t.row.id for t in ticks if not t.hand_set]
        seconds, _ = _timed(lambda: links.save(conn, person.id, ids, link_future=True))
        saves.append(seconds)
        rows += len(ids)
    log(f"gave {rows:,} rows to {len(saves)} people")
    if not saves:
        return []
    return [Timing("people", "link screen rows", sum(screens) / len(screens), rows),
            Timing("people", "save a link", sum(saves) / len(saves), rows)]


def _time_candidate(conn: Connection, work: Path, candidate: Path, runs: int = 3) -> Timing:
    """`candidate` as the next migration, applied to a fresh copy of the database each run (the best run is kept,
    as a copy's time varies with the disk); the copy the app takes before migrating is part of the time."""
    folder = work / "candidate"
    folder.mkdir()
    for _, path in migrations(MIGRATIONS):
        shutil.copy(path, folder / path.name)
    shutil.copy(candidate, folder / f"{latest_version() + 1:03d}_candidate.sql")
    best = float("inf")
    for n in range(runs):
        copy = folder / f"copy{n}.db"
        backup_repo.copy_database(conn, copy)
        seconds, opened = _timed(lambda: connect(str(copy), migrations_dir=folder))
        assert isinstance(opened, Connection)
        opened.close()
        best = min(best, seconds)
    return Timing("migrate", f"apply {candidate.name}", best)


def _best(fn: Callable[[], object], runs: int) -> tuple[float, object]:
    best, out = _timed(fn)
    for _ in range(runs - 1):
        best = min(best, _timed(fn)[0])
    return best, out


def _reads(conn: Connection, db_file: Path) -> list[Timing]:
    page = transactions.list_page(conn, TxnFilter(), 50, 0)
    total = page.total
    mid = date.fromisoformat(page.items[len(page.items) // 2].txn_date) if page.items else date.today()
    month = (mid.replace(day=1), (mid.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1))
    year = (date(mid.year, 1, 1), date(mid.year, 12, 31))
    first = accounts.list_accounts(conn)[0].account.id
    category = next((t.category_key for t in page.items if t.category_key), None)
    m_from, m_to = month[0].isoformat(), month[1].isoformat()

    def listing(f: TxnFilter, offset: int = 0) -> Callable[[], object]:
        return lambda: transactions.list_page(conn, f, 50, offset).items

    cases: list[tuple[str, str, Callable[[], object], int]] = [
        ("list", "first page, all accounts", listing(TxnFilter()), 3),
        ("list", f"page at offset {max(total - 100, 0):,}", listing(TxnFilter(), max(total - 100, 0)), 1),
        ("list", "one account, first page", listing(TxnFilter(account_id=first)), 3),
        ("list", "one month, all accounts", listing(TxnFilter(date_from=m_from, date_to=m_to)), 3),
        ("list", "uncategorised", listing(TxnFilter(uncategorised=True)), 3),
        ("list", "debits only", listing(TxnFilter(direction="debit")), 3),
        ("list", "no transfer link", listing(TxnFilter(transfer="none")), 3),
        ("report", "dashboard summary, one month", lambda: [reports.summary(conn, month[0], month[1])], 3),
        ("report", "dashboard summary, one year", lambda: [reports.summary(conn, year[0], year[1])], 3),
        ("page", "People & payees", lambda: parties.listing(conn), 3),
        ("page", "Recurring", lambda: recurring.listing(conn), 3),
        ("page", "Accounts", lambda: accounts.list_accounts(conn), 3),
        ("page", "waiting counts", lambda: [waiting.counts(conn)], 3),
        ("migrate", "open the database", lambda: [connect(str(db_file)).close()], 3),
    ]
    given = max(people.people(conn), key=lambda p: p.count, default=None)
    if given is not None and given.count:
        cases += [("people", "name suggestions", lambda: people.name_suggestions(conn, given.id).items, 3),
                  ("people", "recent links", lambda: links.recent(conn), 3)]
    if category:
        cases.insert(4, ("list", f"category {category}", listing(TxnFilter(category_key=category)), 3))
    out: list[Timing] = []
    for group, label, fn, runs in cases:
        seconds, result = _best(fn, runs)
        out.append(Timing(group, label, seconds, len(result) if isinstance(result, list) else None))
    return out


def run(accounts_: int, rows: int, work: Path, export: bool = False, load: bool = False,
        log: Callable[[str], None] = print, people_: int = PEOPLE, series: int = MONTHLY,
        migration: Path | None = None) -> Report:
    """Build and measure in `work`, a folder that does not exist yet."""
    if not 1 <= rows <= config.MAX_IMPORT_ROWS:
        raise ValueError(f"rows per account must be 1 to {config.MAX_IMPORT_ROWS}")
    if accounts_ < 1:
        raise ValueError("at least one account")
    if not 0 <= people_ <= MAX_PEOPLE:
        raise ValueError(f"people must be 0 to {MAX_PEOPLE}")
    if not 0 <= series <= PAYEES:
        raise ValueError(f"series must be 0 to {PAYEES}")
    if migration is not None and not migration.is_file():
        raise FileNotFoundError(migration)
    work.mkdir(parents=True)
    uploads = config.UPLOADS_DIR
    config.UPLOADS_DIR = work / "uploads"  # the commit stores each file; keep them out of the real folder
    conn = connect(str(work / "load.db"))
    try:
        start = time.perf_counter()
        data = synthetic(accounts_, rows, monthly=series)
        log(f"generated {sum(len(r) for r in data):,} lines in {time.perf_counter() - start:.1f}s")
        done = _import_all(conn, data, log)
        linked = _give_to_people(conn, people_, log)
        report = Report(transactions.list_page(conn, TxnFilter(), 1, 0).total, (work / "load.db").stat().st_size, done,
                        _reads(conn, work / "load.db") + linked)
        if migration is not None:
            report.reads.append(_time_candidate(conn, work, migration))
        if export or load:
            dest = work / "export.json"
            seconds, _ = _timed(lambda: backup.write_json(conn, dest))
            report.export_bytes = dest.stat().st_size
            report.reads.append(Timing("backup", "JSON export", seconds))
            if load:
                target = connect(str(work / "loaded.db"))
                tracemalloc.start()
                try:
                    report.load_seconds, _ = _timed(lambda: backup.load_json(target, dest))
                    report.load_peak_bytes = tracemalloc.get_traced_memory()[1]
                finally:
                    tracemalloc.stop()
                    target.close()
        return report
    finally:
        conn.close()
        config.UPLOADS_DIR = uploads


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--accounts", type=int, default=10, help="accounts to create (default 10)")
    ap.add_argument("--rows", type=int, default=config.MAX_IMPORT_ROWS, help="rows per account (default the import limit)")
    ap.add_argument("--people", type=int, default=PEOPLE, help=f"people given payees' rows (default {PEOPLE}, up to {MAX_PEOPLE})")
    ap.add_argument("--series", type=int, default=MONTHLY, help=f"payees paid every month (default {MONTHLY}, up to {PAYEES})")
    ap.add_argument("--migration", type=Path, help="a SQL file to time as the next migration, on a copy")
    ap.add_argument("--export", action="store_true", help="also time the JSON export")
    ap.add_argument("--load", action="store_true", help="also load the export into a second database (slow)")
    ap.add_argument("--keep", action="store_true", help="keep the scratch folder and print its path")
    a = ap.parse_args(argv)
    work = Path(tempfile.mkdtemp(prefix="fintrack_load_")) / "run"
    try:
        report = run(a.accounts, a.rows, work, export=a.export, load=a.load, people_=a.people, series=a.series,
                     migration=a.migration)
    finally:
        if a.keep:
            print(f"Scratch folder kept: {work.parent}")
        else:
            shutil.rmtree(work.parent, ignore_errors=True)
    print(f"\n{report.rows:,} rows, database {report.db_bytes / 1e6:.0f} MB")
    for t in report.reads:
        print(f"  {t.group:7s} {t.label:42s} {t.seconds * 1000:9.1f} ms")
    if report.export_bytes is not None:
        print(f"  export file {report.export_bytes / 1e6:.0f} MB")
    if report.load_seconds is not None and report.load_peak_bytes is not None:
        print(f"  load {report.load_seconds:.0f}s, Python peak {report.load_peak_bytes / 1e6:.0f} MB (tracing on)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

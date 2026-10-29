"""Count how good the suggestions are on a copy of the database. Counts only are printed and saved.

    python -m app.tools.measure {transfers,recurring} --db COPY [--out DIR]

The file is opened read-only, so nothing in it can change, and a database from an older app version is
refused instead of migrated. --db is required: copy the database first and measure the copy. The counts are
also saved to <project>/review/measure-<date>.json (git-ignored); a second report on the same day is added to
that file, so before and after can be compared.
"""
import argparse
import json
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from ..repo.db import Connection, open_read_only
from ..narration import parse
from ..repo.measure import (Counts, confirmed_pair_counts, database_counts, hand_set_counts, missed_transfer_counts,
                            payee_rows, series_counts, transfer_link_counts)
from ..repo.transactions import hand_set_person_rows
from ..services import counterparties
from ..services import recurring as recurring_service
from ..services import transfers as transfer_service

ROOT = Path(__file__).resolve().parents[3]


def _same_ref(a: str | None, b: str | None) -> bool:
    return bool(a and a.strip()) and (a or "").strip() == (b or "").strip()


def transfers(conn: Connection) -> Counts:
    """Share right is confirmed over decided. Share found is the matcher's confirmed links over those plus every
    transfer it missed. With nothing to compare there is no share to report."""
    counts = transfer_link_counts(conn)
    decided = counts["confirmed"] + counts["rejected"]
    if decided:
        counts["share_right_pct"] = round(100 * counts["confirmed"] / decided, 1)
    counts.update(missed_transfer_counts(conn))
    known = counts["confirmed"] + counts["missed_transfers"]
    if known:
        counts["found_share_pct"] = round(100 * counts["confirmed"] / known, 1)
    counts.update(confirmed_pair_counts(conn))
    pairs = transfer_service.near_misses(conn)
    counts["near_miss_pairs"] = len(pairs)
    counts["near_miss_shared_ref"] = sum(1 for d, c in pairs if _same_ref(d.ref_no, c.ref_no))
    return counts


def series_split_by_person(conn: Connection) -> int:
    """Payments to one payee (same account, direction and amount) that a person chosen by hand divides: some rows
    were given to the person and others still name the payee, so they form two groups instead of one."""
    groups: set[tuple[int, int, str, int]] = set()
    for t in hand_set_person_rows(conn):
        payee = counterparties.find(conn, parse(t.narration))
        if payee is not None:
            groups.add((t.account_id, payee.id, t.direction, t.amount_paise))
    return sum(1 for g in groups if payee_rows(conn, *g))


def recurring(conn: Connection) -> Counts:
    """Share wrong is dismissed over decided; with nothing decided there is no share to report. The person counts
    are what a move of the person to its own field has to keep."""
    counts = series_counts(conn)
    counts.update(hand_set_counts(conn))
    counts["series_split_by_person"] = series_split_by_person(conn)
    decided = counts["confirmed"] + counts["dismissed"]
    if decided:
        counts["share_wrong_pct"] = round(100 * counts["dismissed"] / decided, 1)
    check = recurring_service.missed_check(conn)
    counts["missed_series"] = check.shown
    counts["false_missed"] = check.unchecked
    counts["possible_miss_groups"] = len(recurring_service.possible_misses(conn))
    return counts


REPORTS: dict[str, Callable[[Connection], Counts]] = {"transfers": transfers, "recurring": recurring}


def save(report: dict[str, Counts], folder: Path) -> Path:
    """Add `report` to today's file in `folder`. Only numbers may be saved."""
    for section, counts in report.items():
        for name, value in counts.items():
            if type(value) not in (int, float):
                raise TypeError(f"counts only: {section}.{name} is not a number")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"measure-{date.today().isoformat()}.json"
    try:
        saved = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    target.write_text(json.dumps({**saved, **report}, indent=1), encoding="utf-8")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("report", choices=sorted(REPORTS))
    ap.add_argument("--db", required=True, help="a copy of the database file")
    ap.add_argument("--out", default=str(ROOT / "review"), help="folder for the saved counts")
    a = ap.parse_args(argv)
    path = Path(a.db)
    if not path.is_file():
        print(f"No database at {path}. Nothing was measured.")
        return 1
    conn = open_read_only(str(path))
    try:
        report = {"database": database_counts(conn), a.report: REPORTS[a.report](conn)}
    finally:
        conn.close()
    target = save(report, Path(a.out))
    for section, counts in report.items():
        print(section)
        for name, value in counts.items():
            print(f"  {name}: {value}")
    print(f"saved to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

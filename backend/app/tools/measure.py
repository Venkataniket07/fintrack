"""Count how good the suggestions are on a copy of the database. Counts only are printed and saved.

    python -m app.tools.measure {transfers,recurring,pairs} --db COPY [--out DIR]
    python -m app.tools.measure entities --db COPY [--top N]
    python -m app.tools.measure categories --db COPY --rules PROPOSED.yaml [--out DIR]

The file is opened read-only, so nothing in it can change, and a database from an older app version is
refused instead of migrated. --db is required: copy the database first and measure the copy. The counts are
also saved to <project>/review/measure-<date>.json (git-ignored); a second report on the same day is added to
that file, so before and after can be compared. `entities` lists UPI IDs, so it is only printed and never saved.
`categories` runs the proposed categories file over the rows without writing and counts what would move.
"""
import argparse
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path

from ..categorize import Categories, CategoryFileError, categorize, load_categories
from ..entities import Entities, clues, match_entity, read_entities
from ..names import Candidate, suggest_pairs
from ..repo.db import Connection, open_read_only
from ..narration import parse
from ..repo.measure import (Counts, CategoryRow, category_rows, confirmed_pair_counts, database_counts, hand_set_counts, missed_transfer_counts,
                            parsed_narrations, payee_names, payee_rows, series_counts, transfer_link_counts, upi_id_counts)
from ..rules_file import FileProblem
from ..repo.transactions import hand_set_person_rows
from ..services import counterparties
from ..services import recurring as recurring_service
from ..services import transfers as transfer_service

ROOT = Path(__file__).resolve().parents[3]
TOP_UPI_IDS = 30
_PHONE_ID = re.compile(r"\d{10}@")  # a person's number, so it is counted and never listed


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


def pairs(conn: Connection) -> Counts:
    """Payees that may be one, per kind: how many payees, pairs at level 1 and level 2, and payees in at least one
    pair. `seconds` is the time to compare them all, because every payee of a kind is compared with every other."""
    found = payee_names(conn)
    started = time.perf_counter()
    listed = suggest_pairs([Candidate(*p) for p in found])
    counts: Counts = {}
    for kind in ("person", "merchant", "institution"):
        of_kind = [p for p in listed if p.kind == kind]
        counts[f"{kind}_payees"] = sum(1 for _, k, _ in found if k == kind)
        counts[f"{kind}_pairs_level_1"] = sum(1 for p in of_kind if p.level == 1)
        counts[f"{kind}_pairs_level_2"] = sum(1 for p in of_kind if p.level == 2)
        counts[f"{kind}_in_a_pair"] = len({i for p in of_kind for i in (p.low_id, p.high_id)})
    counts["seconds"] = round(time.perf_counter() - started, 2)
    return counts


def _is_spend(row: CategoryRow, key: str | None, cats: Categories) -> bool:
    """A debit that reaches the Spends total: not in a confirmed transfer, not left out, not an investment."""
    if row.direction != "debit" or row.linked:
        return False
    cat = None if key is None else cats.get(key)
    return cat is None or not (cat.exclude_from_spend or cat.kind == "investment")


def categories(conn: Connection, current: Categories, proposed: Categories) -> Counts:
    """What `proposed` would change. Before is what the rows hold now (spends judged by `current`); after is the
    proposed rules over every row that was not set by hand. Spends are paise per month; a category with no rule
    is "none". Only category keys from the two files name a count."""
    counts: Counts = {"rows": 0, "hand_set_rows": 0, "rows_that_change": 0}
    before: Counter[str] = Counter()
    after: Counter[str] = Counter()
    moved: Counter[str] = Counter()
    spend_before: Counter[str] = Counter()
    spend_after: Counter[str] = Counter()
    for row in category_rows(conn):
        key = row.category_key
        new = key if row.category_source == "manual" else categorize(parse(row.narration), row.direction, proposed)[0]
        counts["rows"] += 1
        counts["hand_set_rows"] += row.category_source == "manual"
        before[key or "none"] += 1
        after[new or "none"] += 1
        if new != key:
            counts["rows_that_change"] += 1
            moved[f"{key or 'none'} to {new or 'none'}"] += 1
        month = row.txn_date[:7]
        if _is_spend(row, key, current):
            spend_before[month] += row.amount_paise
        if _is_spend(row, new, proposed):
            spend_after[month] += row.amount_paise
    counts.update({f"rows before {k}": n for k, n in sorted(before.items())})
    counts.update({f"rows after {k}": n for k, n in sorted(after.items())})
    counts.update({f"moved {k}": n for k, n in sorted(moved.items())})
    for month in sorted({*spend_before, *spend_after}):
        counts[f"spend_paise before {month}"] = spend_before[month]
        counts[f"spend_paise after {month}"] = spend_after[month]
    return counts


REPORTS: dict[str, Callable[[Connection], Counts]] = {"transfers": transfers, "recurring": recurring, "pairs": pairs}


def entities(conn: Connection, top: int = TOP_UPI_IDS) -> tuple[Counts, list[tuple[str, int]]]:
    """The totals, and the `top` most frequent UPI IDs with their row counts (ties by name). Phone-number IDs are
    only counted. The listed IDs are names, so this report is for the screen and must not go through `save`."""
    counts = upi_id_counts(conn)
    phone = {vpa: n for vpa, n in counts.items() if _PHONE_ID.match(vpa)}
    named = sorted(((vpa, n) for vpa, n in counts.items() if vpa not in phone), key=lambda item: (-item[1], item[0]))
    totals: Counts = {"rows_with_upi_id": sum(counts.values()), "phone_number_rows": sum(phone.values()),
                      "distinct_upi_ids": len(named)}
    return totals, named[:top]


def business_catches(conn: Connection, known: Entities) -> Counts:
    """Rows each term of the known-business list catches, "<key> <how> <term>", every term listed even at 0. A row
    counts once, for the term that decided it. This shows a pattern that is too wide, or one that never fires."""
    caught = Counter(f"{m.entity.key} {m.how} {m.term}" for n in parsed_narrations(conn)
                     if (m := match_entity(n, known)))
    counts: Counts = {f"{e.key} {how} {term}": caught[f"{e.key} {how} {term}"] for e in known.items for how, term in clues(e)}
    counts["rows_in_a_known_business"] = sum(caught.values())
    return counts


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
    ap.add_argument("report", choices=sorted([*REPORTS, "entities", "categories"]))
    ap.add_argument("--db", required=True, help="a copy of the database file")
    ap.add_argument("--out", default=str(ROOT / "review"), help="folder for the saved counts")
    ap.add_argument("--rules", help="categories: the proposed categories file")
    ap.add_argument("--top", type=int, default=TOP_UPI_IDS, help="entities: how many UPI IDs to list")
    a = ap.parse_args(argv)
    path = Path(a.db)
    if not path.is_file():
        print(f"No database at {path}. Nothing was measured.")
        return 1
    proposed = current = None
    if a.report == "categories":
        if not a.rules:
            print("categories needs --rules, the proposed categories file. Nothing was measured.")
            return 1
        try:
            proposed, current = load_categories(Path(a.rules)), load_categories()
        except CategoryFileError as e:
            print(f"{e} Nothing was measured.")
            return 1
    conn = open_read_only(str(path))
    if a.report == "entities":
        try:
            totals, listed = entities(conn, a.top)
        finally:
            conn.close()
        print("entities")
        for name, value in totals.items():
            print(f"  {name}: {value}")
        print(f"  top {len(listed)} UPI IDs, rows each:")
        for vpa, n in listed:
            print(f"  {vpa}: {n}")
        known = read_entities()
        if isinstance(known, FileProblem):
            print(f"  {known.text()}")
        else:
            conn = open_read_only(str(path))
            try:
                print("  rows each term of entities.yaml catches:")
                for name, value in business_catches(conn, known).items():
                    print(f"  {name}: {value}")
            finally:
                conn.close()
        return 0
    try:
        counts = categories(conn, current, proposed) if current and proposed else REPORTS[a.report](conn)
        report = {"database": database_counts(conn), a.report: counts}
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

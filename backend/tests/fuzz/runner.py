"""Bounded preview checks. Replay a saved input with `python -m tests.fuzz.runner <input>`."""

import argparse
import hashlib
import json
from collections import Counter
from collections.abc import Callable
from datetime import date
from pathlib import Path

from app import isolated
from tests.fuzz.corpus import INPUT_LIMIT, Seed, mutate

TIMEOUT = 90
IDLE_TIMEOUT = 20
MEMORY = 2 * 1024 * 1024 * 1024
REFUSALS = {"unsupported_file", "unreadable", "too_many_rows", "file_too_large", "too_many_pages",
            "encrypted_workbook", "no_transactions", "no_text"}


def check(data: bytes, name: str, password: str | None, expected_rows: int | None = None) -> str:
    from app import checks, config, money, parsers
    from app.services import preview

    # The whole preview is already confined by the harness, including post-parse validation.
    config.PARSE_ISOLATED = False
    try:
        token = preview.hold_file(name, data, password)
        held = preview.held(token)
        assert 0 < len(held.txns) <= config.MAX_IMPORT_ROWS
        if expected_rows is not None:
            assert len(held.txns) == expected_rows, "unchanged seed lost rows"
        assert len(held.flags) == len(held.file_rows) == len(held.txns)
        assert held.file_hash == hashlib.sha256(data).hexdigest()
        dates = [row.txn_date for row in held.txns]
        assert dates == sorted(dates)
        for row in held.txns:
            assert date.fromisoformat(row.txn_date).isoformat() == row.txn_date
            assert type(row.amount_paise) is int and 0 < row.amount_paise <= money.MAX_PAISE
            assert row.balance_paise is None or (type(row.balance_paise) is int and abs(row.balance_paise) <= money.MAX_PAISE)
            assert len(row.narration) <= checks.MAX_NARRATION
            assert row.direction in {"debit", "credit"}
        return "accepted"
    except parsers.PasswordRequired:
        assert expected_rows is None, "unchanged seed unexpectedly requires a password"
        return "password_required"
    except preview.PreviewError as error:
        assert expected_rows is None, f"unchanged seed refused: {error.code}"
        assert error.code in REFUSALS, f"unexpected refusal: {error.code}"
        return error.code
    finally:
        preview.forget_all()


def exercise(seed: Seed, count: int, random_seed: str, directory: str,
             progress: Callable[[int, int], None]) -> dict[str, int]:
    work = Path(directory)
    outcomes: Counter[str] = Counter()
    for index in range(count):
        data = mutate(seed, index, random_seed)
        sample = work / f"current.{seed.name.rsplit('.', 1)[1]}"
        sample.write_bytes(data)
        (work / "current.json").write_text(json.dumps({
            "seed": seed.name, "random_seed": random_seed, "index": index,
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "input": str(sample),
        }), encoding="utf-8")
        progress(index, count)
        try:
            outcome = check(data, seed.name, seed.password, seed.rows if index == 0 else None)
        except Exception as error:
            raise AssertionError(f"{seed.name}, mutation {index}: {type(error).__name__}: {error}") from error
        outcomes[outcome] += 1
    (work / "summary.json").write_text(json.dumps(dict(outcomes), sort_keys=True), encoding="utf-8")
    return dict(outcomes)


def run_corpus(seed: Seed, count: int, random_seed: str, work: Path) -> dict[str, int]:
    try:
        return isolated.run(exercise, (seed, count, random_seed, str(work)), timeout=TIMEOUT,
                            idle=IDLE_TIMEOUT, memory=MEMORY, on_progress=lambda *_: None)
    except Exception as error:
        raise AssertionError(f"{seed.name}: {error}. Replay input and metadata are in {work}") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--password", help="Password for an invented encrypted seed")
    args = parser.parse_args()
    with args.input.open("rb") as source:
        data = source.read(INPUT_LIMIT + 1)
    if len(data) > INPUT_LIMIT:
        parser.error("input exceeds the 256 KiB fuzz budget")
    print(isolated.run(check, (data, args.input.name, args.password), timeout=IDLE_TIMEOUT, memory=MEMORY))


if __name__ == "__main__":
    main()

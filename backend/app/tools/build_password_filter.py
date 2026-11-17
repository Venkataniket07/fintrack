"""Build the filter of leaked passwords (`backend/data/weak_passwords.bloom`) from a plain list, one password per line.

    python -m app.tools.build_password_filter LIST [--out FILE] [--rate 1e-5]

Each line is normalised as a new password is (`password_strength.normalise`) and kept when it could get past the
other rules: at least `COVERED_FROM` characters and `MIN_DISTINCT` different ones. The file written holds bits, not
the passwords, and the tool prints counts only. The list is yours to download (see `backend/data/README.md`); the
tool makes no network call. An existing OUT is replaced, so check it with `git diff --stat` before committing.
"""

import argparse
import os
import sys
import tempfile
from collections.abc import Iterable
from pathlib import Path

from app import bloom, password_strength

DEFAULT_RATE = 1e-5  # one new password in 100,000 that never leaked is refused as if it had
MAX_ENTRY = 256  # the longest a password can be; a longer line is not one


def entries(lines: Iterable[str]) -> tuple[set[str], int]:
    """The distinct normalised passwords worth holding, and how many lines were read."""
    keep: set[str] = set()
    read = 0
    for line in lines:
        read += 1
        plain = password_strength.normalise(line.rstrip("\r\n"))
        if password_strength.COVERED_FROM <= len(plain) <= MAX_ENTRY and len(set(plain)) >= password_strength.MIN_DISTINCT:
            keep.add(plain)
    return keep, read


def build(source: Path, out: Path, rate: float) -> tuple[int, int, bloom.Bloom]:
    with open(source, encoding="utf-8", errors="ignore") as f:
        keep, read = entries(f)
    if not keep:
        raise ValueError("no line of the list can be a new password, so there is nothing to build")
    filt = bloom.Bloom.sized(len(keep), rate)
    for plain in sorted(keep):  # sorted: the same list always gives the same bytes
        filt.add(plain)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=out.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(filt.to_bytes())
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return read, len(keep), filt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="build_password_filter", description="Build the leaked-password filter from a list.")
    ap.add_argument("list", type=Path, help="a text file with one password per line")
    ap.add_argument("--out", type=Path, default=password_strength.FILTER_FILE, help="the filter file to write")
    ap.add_argument("--rate", type=float, default=DEFAULT_RATE, help="chance a password not in the list is refused")
    args = ap.parse_args(argv)
    try:
        read, kept, filt = build(args.list, args.out, args.rate)
    except (OSError, ValueError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"Read {read:,} lines, kept {kept:,} passwords of {password_strength.COVERED_FROM} or more characters. "
          f"Wrote {args.out} ({len(filt.to_bytes()):,} bytes, {filt.hashes} hashes, about {args.rate:g} refused by mistake).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

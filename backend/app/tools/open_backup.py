"""Open a sealed backup (`fintrack-backup-<date>.ftbackup`) into the zip it holds.

    python -m app.tools.open_backup FILE [OUT.zip]

The passphrase is asked for, never taken on the command line. The zip is written beside the file unless OUT is given,
and an existing file is never overwritten. It holds your password hash and statements, so remove it once restored.
"""

import argparse
import getpass
import sys
from pathlib import Path

from app import backup_crypt


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="open_backup", description="Open a sealed FinTrack backup into a zip.")
    ap.add_argument("file", type=Path, help="the .ftbackup file")
    ap.add_argument("out", type=Path, nargs="?", help="the zip to write (default: the file's name with .zip)")
    args = ap.parse_args(argv)
    out = args.out or args.file.with_suffix(".zip")
    if out.exists():
        print(f"{out} already exists; it is not overwritten.", file=sys.stderr)
        return 2
    try:
        backup_crypt.open_sealed(args.file, out, getpass.getpass("Backup passphrase: "))
    except (backup_crypt.BackupCryptError, OSError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Seal and open a backup file with a passphrase. Pure file work: no database, no network.

A backup zip holds the password hash and every statement, so one kept on a cloud drive or a USB stick is as private
as its weakest copy. Sealed, it needs the passphrase. The file is AES-256-GCM in 1 MiB chunks (the STREAM
construction: each chunk's nonce carries its number and whether it is the last, so a cut-off, reordered or
spliced file fails to open), under a key from scrypt. The header is authenticated too.

Layout: magic, salt (16), scrypt log2(n), r, p, nonce prefix (7), chunk size (4, big-endian), then the chunks.
"""

import hashlib
import os
import secrets
import struct
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"FTBK1\n"
SUFFIX = ".ftbackup"
MIN_PASSPHRASE = 12
MAX_PASSPHRASE = 256
CHUNK = 1024 * 1024
_TAG = 16
_N_LOG2, _R, _P = 17, 8, 1  # 128 MiB and about 0.3 s: an offline guesser pays it for every guess
_HEADER = struct.Struct(">16sBBB7sI")


class BackupCryptError(ValueError):
    """The message is for the user."""


class BadPassphrase(BackupCryptError):
    pass


class NotABackup(BackupCryptError):
    pass


class CannotOpen(BackupCryptError):
    """Wrong passphrase, or a file that is damaged: the two cannot be told apart, and a guess should not learn which."""


def _key(passphrase: str, salt: bytes, n_log2: int, r: int, p: int) -> bytes:
    n = 1 << n_log2
    return hashlib.scrypt(passphrase.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r * p + 2**20, dklen=32)


def _nonce(prefix: bytes, index: int, last: bool) -> bytes:
    return prefix + index.to_bytes(4, "big") + (b"\x01" if last else b"\x00")


def check_passphrase(passphrase: str) -> None:
    if not MIN_PASSPHRASE <= len(passphrase) <= MAX_PASSPHRASE:
        raise BadPassphrase(f"Use {MIN_PASSPHRASE} to {MAX_PASSPHRASE} characters for the backup passphrase.")


def seal(src: Path, dest: Path, passphrase: str) -> None:
    """Write `dest` from `src`. Never overwrites; a failure leaves no `dest` this call made."""
    check_passphrase(passphrase)
    salt, prefix = secrets.token_bytes(16), secrets.token_bytes(7)
    header = MAGIC + _HEADER.pack(salt, _N_LOG2, _R, _P, prefix, CHUNK)
    aead = AESGCM(_key(passphrase, salt, _N_LOG2, _R, _P))
    with open(dest, "xb") as out:  # "x" first: a file that already exists is not ours to remove
        try:
            with open(src, "rb") as f:
                out.write(header)
                index, block = 0, f.read(CHUNK)
                while True:
                    ahead = f.read(CHUNK)
                    out.write(aead.encrypt(_nonce(prefix, index, not ahead), block, header))
                    if not ahead:
                        break
                    index, block = index + 1, ahead
            out.flush()
            os.fsync(out.fileno())
        except BaseException:
            out.close()
            dest.unlink(missing_ok=True)
            raise


def open_sealed(src: Path, dest: Path, passphrase: str) -> None:
    """Write the original to `dest`. Never overwrites; a failure leaves no `dest` this call made."""
    with open(src, "rb") as f:
        if f.read(len(MAGIC)) != MAGIC:
            raise NotABackup(f"{src.name} is not a sealed FinTrack backup.")
        raw = f.read(_HEADER.size)
        if len(raw) != _HEADER.size:
            raise NotABackup(f"{src.name} is cut short.")
        salt, n_log2, r, p, prefix, size = _HEADER.unpack(raw)
        if not (10 <= n_log2 <= 20 and 1 <= r <= 16 and 1 <= p <= 4 and 0 < size <= 64 * CHUNK):
            raise NotABackup(f"{src.name} is not a sealed FinTrack backup.")  # a bound, so a forged header cannot cost gigabytes
        header = MAGIC + raw
        aead = AESGCM(_key(passphrase, salt, n_log2, r, p))
        with open(dest, "xb") as out:
            try:
                index, block = 0, f.read(size + _TAG)
                while True:
                    ahead = f.read(size + _TAG)
                    try:
                        out.write(aead.decrypt(_nonce(prefix, index, not ahead), block, header))
                    except InvalidTag:
                        raise CannotOpen("The passphrase is wrong, or the file is damaged.") from None
                    if not ahead:
                        break
                    index, block = index + 1, ahead
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                out.close()
                dest.unlink(missing_ok=True)
                raise

"""Sealing a backup with a passphrase. Invented bytes."""

import os
from pathlib import Path

import pytest

from app import backup_crypt as bc

PASS = "a long test passphrase"


@pytest.fixture(autouse=True)
def cheap_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bc, "_N_LOG2", 10)  # the real cost is 128 MiB per guess; the tests need not pay it


def sealed(tmp_path: Path, data: bytes, name: str = "a") -> tuple[Path, Path]:
    src = tmp_path / f"{name}.zip"
    src.write_bytes(data)
    dest = tmp_path / f"{name}{bc.SUFFIX}"
    bc.seal(src, dest, PASS)
    return src, dest


@pytest.mark.parametrize("size", [0, 1, bc.CHUNK - 1, bc.CHUNK, bc.CHUNK + 1, 3 * bc.CHUNK + 7])
def test_what_is_sealed_opens_to_the_same_bytes(tmp_path: Path, size: int) -> None:
    data = os.urandom(size)
    _, dest = sealed(tmp_path, data)
    back = tmp_path / "back.zip"
    bc.open_sealed(dest, back, PASS)
    assert back.read_bytes() == data


def test_the_sealed_file_holds_no_plain_bytes(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, b"PRIVATE-STATEMENT-TEXT" * 1000)
    assert b"PRIVATE" not in dest.read_bytes() and dest.read_bytes().startswith(bc.MAGIC)


def test_each_seal_is_different(tmp_path: Path) -> None:
    _, one = sealed(tmp_path, b"same", "one")
    _, two = sealed(tmp_path, b"same", "two")
    assert one.read_bytes() != two.read_bytes()


def test_a_wrong_passphrase_is_refused_and_leaves_nothing(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, b"data")
    back = tmp_path / "back.zip"
    with pytest.raises(bc.CannotOpen):
        bc.open_sealed(dest, back, "another long passphrase")
    assert not back.exists()


def test_a_cut_off_file_is_refused(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, os.urandom(2 * bc.CHUNK + 5))
    whole = dest.read_bytes()
    for keep in (len(whole) - 1, len(whole) - (bc.CHUNK + 16), len(bc.MAGIC) + 5):
        short = tmp_path / "short"
        short.write_bytes(whole[:keep])
        with pytest.raises(bc.BackupCryptError):
            bc.open_sealed(short, tmp_path / "out", PASS)
        assert not (tmp_path / "out").exists()


def test_a_changed_byte_anywhere_is_refused(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, os.urandom(100))
    whole = dest.read_bytes()
    for at in (0, len(bc.MAGIC) + 2, len(whole) // 2, len(whole) - 1):
        bad = bytearray(whole)
        bad[at] ^= 1
        (tmp_path / "bad").write_bytes(bytes(bad))
        with pytest.raises(bc.BackupCryptError):
            bc.open_sealed(tmp_path / "bad", tmp_path / "out", PASS)


def test_swapped_chunks_are_refused(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, os.urandom(3 * bc.CHUNK))
    whole = dest.read_bytes()
    head = len(bc.MAGIC) + bc._HEADER.size
    size = bc.CHUNK + 16
    swapped = whole[:head] + whole[head + size:head + 2 * size] + whole[head:head + size] + whole[head + 2 * size:]
    (tmp_path / "sw").write_bytes(swapped)
    with pytest.raises(bc.CannotOpen):
        bc.open_sealed(tmp_path / "sw", tmp_path / "out", PASS)


def test_something_that_is_not_a_backup_is_named_as_such(tmp_path: Path) -> None:
    other = tmp_path / "x.zip"
    other.write_bytes(b"PK\x03\x04 a plain zip")
    with pytest.raises(bc.NotABackup):
        bc.open_sealed(other, tmp_path / "out", PASS)


def test_a_forged_header_cannot_ask_for_a_huge_key(tmp_path: Path) -> None:
    _, dest = sealed(tmp_path, b"data")
    raw = bytearray(dest.read_bytes())
    raw[len(bc.MAGIC) + 16] = 30  # scrypt log2(n)
    (tmp_path / "forged").write_bytes(bytes(raw))
    with pytest.raises(bc.NotABackup):
        bc.open_sealed(tmp_path / "forged", tmp_path / "out", PASS)


def test_a_weak_passphrase_is_refused_before_any_work(tmp_path: Path) -> None:
    src = tmp_path / "a.zip"
    src.write_bytes(b"x")
    with pytest.raises(bc.BadPassphrase):
        bc.seal(src, tmp_path / "a.ftbackup", "short")
    assert not (tmp_path / "a.ftbackup").exists()


def test_it_never_overwrites(tmp_path: Path) -> None:
    src, dest = sealed(tmp_path, b"data")
    before = dest.read_bytes()
    with pytest.raises(FileExistsError):
        bc.seal(src, dest, PASS)
    assert dest.read_bytes() == before

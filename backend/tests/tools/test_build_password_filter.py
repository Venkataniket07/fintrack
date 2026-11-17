"""The tool that builds the leaked-password filter. The lists are invented."""

from pathlib import Path

import pytest

from app.bloom import Bloom
from app.tools import build_password_filter as tool

LIST = [
    "amber lantern quartz",      # kept: 19 characters once spaces go
    "Amber-Lantern-Quartz",      # the same password once normalised, so one entry
    "short1",                    # under the covered length
    "aaaaaaaaaaaaaaaa",          # too few different characters: refused by the shape rule anyway
    "violet.kettle.harbour",
    "",
    "x" * 300,                   # not a password
]


def write(tmp_path: Path, lines: list[str]) -> Path:
    src = tmp_path / "list.txt"
    src.write_text("\n".join(lines), encoding="utf-8")
    return src


def test_only_passwords_that_could_pass_the_other_rules_are_kept() -> None:
    keep, read = tool.entries(LIST)
    assert keep == {"amberlanternquartz", "violetkettleharbour"}
    assert read == len(LIST)


def test_the_filter_written_finds_the_list_and_nothing_else(tmp_path: Path) -> None:
    out = tmp_path / "out" / "f.bloom"
    read, kept, _ = tool.build(write(tmp_path, LIST), out, 1e-6)
    filt = Bloom.from_bytes(out.read_bytes())
    assert (read, kept, filt.items) == (len(LIST), 2, 2)
    assert "amberlanternquartz" in filt and "violetkettleharbour" in filt
    assert "short1" not in filt and "granite-meadow-plover" not in filt
    assert list(out.parent.iterdir()) == [out]  # no half-written file left


def test_the_same_list_gives_the_same_file(tmp_path: Path) -> None:
    src = write(tmp_path, LIST)
    tool.build(src, tmp_path / "a.bloom", 1e-6)
    tool.build(src, tmp_path / "b.bloom", 1e-6)
    assert (tmp_path / "a.bloom").read_bytes() == (tmp_path / "b.bloom").read_bytes()


def test_the_file_holds_no_password_text(tmp_path: Path) -> None:
    out = tmp_path / "f.bloom"
    tool.build(write(tmp_path, LIST), out, 1e-6)
    raw = out.read_bytes()
    assert b"amber" not in raw and b"violet" not in raw


def test_the_tool_prints_counts_and_never_a_password(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "f.bloom"
    assert tool.main([str(write(tmp_path, LIST)), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "kept 2 passwords" in printed
    assert "amber" not in printed and "violet" not in printed


def test_a_list_with_nothing_usable_is_refused_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "f.bloom"
    assert tool.main([str(write(tmp_path, ["short", "aaaaaaaaaaaa"])), "--out", str(out)]) == 1
    assert not out.exists()
    assert "nothing to build" in capsys.readouterr().err


def test_a_missing_list_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert tool.main([str(tmp_path / "nope.txt"), "--out", str(tmp_path / "f.bloom")]) == 1
    assert capsys.readouterr().err


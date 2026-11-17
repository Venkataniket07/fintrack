"""The weak-password check: a short list of well-known choices, two shape rules and the filter of leaked passwords.
All data is invented, except that the well-known passwords the filter must refuse are the ones every list holds."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.bloom import Bloom

from app import password_strength


def test_the_list_is_written_the_way_a_password_is_compared() -> None:
    for entry in password_strength.COMMON:
        assert entry == password_strength.normalise(entry), entry
    assert len(password_strength.COMMON) == len(set(password_strength.COMMON))


@pytest.mark.parametrize("password", ["password1234", "Password 1234", "PASSWORD-1234", "correct horse battery staple",
                                      "1q2w3e4r5t6y", "p@ssw0rd1234"])
def test_a_well_known_password_is_refused_whatever_its_case_or_separators(password: str) -> None:
    assert password_strength.weak(password)


@pytest.mark.parametrize("password", ["aaaaaaaaaaaa", "abababababab", "121212121212", "abcdabcdabcd"])
def test_a_password_made_of_a_few_characters_repeated_is_refused(password: str) -> None:
    assert password_strength.weak(password)


@pytest.mark.parametrize("password", ["my-own-long-sentence", "violet kettle 7 harbour",
                                      "tr0ub4dor&3-and-more", "b7k2m9q4x1p6", "amber-lantern-quartz-7"])
def test_an_ordinary_long_password_is_accepted(password: str) -> None:
    assert not password_strength.weak(password)


@pytest.fixture
def fresh_filter() -> Iterator[None]:
    """The filter is read once; a test that points it at another file must leave the cache empty after."""
    password_strength.breached.cache_clear()
    yield
    password_strength.breached.cache_clear()


LEAKED = ["password1234567890", "qwertyuiop1234", "a1b2c3d4e5f6", "1234567890qwerty"]


@pytest.mark.parametrize("password", LEAKED)
def test_a_leaked_password_the_short_list_lacks_is_refused_by_the_filter(password: str) -> None:
    assert password_strength.normalise(password) not in password_strength.COMMON
    assert password_strength.weak(password)


def test_separators_and_case_do_not_hide_a_leaked_password() -> None:
    assert password_strength.weak("Pass Word 1234 5678 90")
    assert password_strength.weak("QWERTYUIOP-1234")


def test_the_shipped_filter_holds_the_list_it_was_built_from() -> None:
    leaked = password_strength.breached()
    assert leaked is not None
    assert leaked.items > 600_000
    assert password_strength.FILTER_FILE.stat().st_size < 3_000_000  # it is committed, so it stays small


def test_only_a_password_of_the_covered_length_is_looked_up(monkeypatch: pytest.MonkeyPatch) -> None:
    short = Bloom.sized(10, 1e-6)
    short.add("abcdefghijk")  # 11 characters
    long = Bloom.sized(10, 1e-6)
    long.add("abcdefghijkl")  # 12
    monkeypatch.setattr(password_strength, "breached", lambda: short)
    assert not password_strength.weak("abcdefghijk")
    monkeypatch.setattr(password_strength, "breached", lambda: long)
    assert password_strength.weak("abcdefghijkl")


def test_a_missing_filter_file_is_logged_and_the_other_rules_still_run(
        fresh_filter: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(password_strength, "FILTER_FILE", tmp_path / "gone.bloom")
    with caplog.at_level(logging.WARNING, logger="app.password_strength"):
        assert not password_strength.weak("a1b2c3d4e5f6")  # leaked, but there is no filter to say so
        assert password_strength.weak("aaaaaaaaaaaa")
    assert "gone.bloom" in caplog.text


def test_a_damaged_filter_file_is_treated_like_a_missing_one(
        fresh_filter: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    bad = tmp_path / "bad.bloom"
    bad.write_bytes(b"not a filter")
    monkeypatch.setattr(password_strength, "FILTER_FILE", bad)
    assert not password_strength.weak("a1b2c3d4e5f6")

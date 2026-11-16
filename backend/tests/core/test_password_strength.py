"""The weak-password check: a short list of well-known choices and two shape rules. All data is invented."""

import pytest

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


@pytest.mark.parametrize("password", ["my-own-long-sentence", "violet kettle 7 harbour", "a1b2c3d4e5f6",
                                      "tr0ub4dor&3-and-more"])
def test_an_ordinary_long_password_is_accepted(password: str) -> None:
    assert not password_strength.weak(password)

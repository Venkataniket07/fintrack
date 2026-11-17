"""A check for a new password that needs no network: a short list of the choices that every guessing run tries
first, two shape rules, and a filter of passwords from public breaches (`data/weak_passwords.bloom`, built by
`app.tools.build_password_filter`). The lockout is what limits guessing; this closes the cheap and the already
leaked guesses.

Only the new password is checked. A password already set stays valid, so nobody is locked out by a rule change."""

import logging
from functools import lru_cache
from pathlib import Path

from app.bloom import Bloom, BloomError

log = logging.getLogger(__name__)

FILTER_FILE = Path(__file__).resolve().parents[1] / "data" / "weak_passwords.bloom"
# The filter holds no password shorter than this once normalised: the length rule refuses a shorter one first,
# so the filter's room goes to the passwords that can get this far.
COVERED_FROM = 12
MIN_DISTINCT = 5  # "abababababab" and "111111111111" pass a length rule and fall to the first guess

# Written the way `normalise` leaves a password: lower case, with no spaces, hyphens, underscores or dots.
# Shorter than the minimum length are left out, since the length rule refuses them first.
COMMON = frozenset({
    "password1234", "password12345", "password123456", "password1234567", "passwordpassword", "password@1234",
    "password@12345", "passw0rd1234", "passw0rd12345", "p@ssw0rd1234", "p@ssw0rd@123", "p@ssword1234",
    "p@ssword12345", "pa$$word1234", "123456789012", "1234567890123", "12345678901234", "123456789123",
    "123456123456", "123123123123", "111111111111", "000000000000", "999999999999", "112233445566",
    "1q2w3e4r5t6y", "1q2w3e4r5t6y7u", "1qaz2wsx3edc", "1qazxsw23edc", "qazwsxedcrfv", "qwertyuiop12",
    "qwertyuiop123", "qwertyuiopas", "qwertyuiopasdf", "qwertyuiopasdfghjkl", "qwerty123456", "qwerty1234567",
    "qwertyqwerty", "asdfghjkl123", "asdfghjklqwe", "asdfghjklzxcvbnm", "asdf1234asdf", "zxcvbnm12345",
    "123qweasdzxc", "abcdefghijkl", "abcdefghijklmnop", "abcdefghijklmnopqrstuvwxyz", "abcd12345678",
    "abc123abc123", "iloveyou1234", "iloveyou12345", "iloveyouforever", "letmeinletmein", "letmein123456",
    "welcomewelcome", "welcome12345", "welcome123456", "welcome@12345", "administrator", "administrator1",
    "administrator123", "adminadminadmin", "admin@123456", "admin123456", "changeme1234", "changemechangeme",
    "trustno1trustno1", "monkeymonkey", "dragondragon", "footballfootball", "baseball1234", "superman1234",
    "princess1234", "sunshine1234", "mynameis1234", "thequickbrownfox", "correcthorsebatterystaple",
    "thisisapassword", "mypasswordis1234", "mypassword1234", "fintrack12345", "fintrackfintrack",
})


def normalise(password: str) -> str:
    return "".join(c for c in password.casefold() if not c.isspace() and c not in "-_.")


@lru_cache(maxsize=1)
def breached() -> Bloom | None:
    """The filter of leaked passwords, read once. A missing or damaged file is logged and the other rules still
    run: setting a password must not stop because a data file is gone."""
    try:
        return Bloom.from_bytes(FILTER_FILE.read_bytes())
    except (OSError, BloomError) as e:
        log.warning("%s: %s. New passwords are not checked against leaked ones.", FILTER_FILE.name, e)
        return None


def weak(password: str) -> bool:
    """True for a password that is on the short list, is built from too few different characters, or is in the
    filter of leaked passwords (which can, rarely, refuse a password that never leaked)."""
    plain = normalise(password)
    if plain in COMMON or len(set(plain)) < MIN_DISTINCT:
        return True
    leaked = breached()
    return leaked is not None and len(plain) >= COVERED_FROM and plain in leaked

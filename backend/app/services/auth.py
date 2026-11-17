"""The one app password and login sessions. The session limits are saved by the Settings page, with the
defaults and the lockout limits in app.config. The password and the
session token are never stored, logged or returned; only their hashes reach the database."""

import hashlib
import hmac
import logging
import math
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from app import breach_online, config, password_strength
from app.repo import auth, settings
from app.repo.auth import Credential, NewHash
from app.repo.db import Connection, transaction

log = logging.getLogger(__name__)  # the audit trail: what happened, never a password, code or token

# Stored with each hash, so a later cost change still verifies old hashes.
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
MIN_LENGTH, MAX_LENGTH = 12, 256
WEAK_MESSAGE = "That password is too easy to guess. Choose a different one."
_TOUCH_EVERY = timedelta(minutes=1)  # last_seen_at is written at most this often
# What the Settings page accepts, in seconds. The idle floor leaves room for the warning and for the once-a-minute
# write of last_seen_at; the idle ceiling is no more than the shortest absolute limit.
IDLE_BOUNDS = (2 * 60, 60 * 60)
MAX_BOUNDS = (60 * 60, 24 * 60 * 60)
_IDLE_KEY, _MAX_KEY = "session_idle_seconds", "session_max_seconds"
# 32 letters and digits, so each of the 25 characters of a recovery code is 5 bits (125 in all). I, O, 0 and 1 are
# left out because the code is copied by eye from paper.
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_GROUPS, _CODE_GROUP_SIZE = 5, 5


class AuthError(Exception):
    """The message is shown to the user."""


class NotSetUp(AuthError):
    pass


class AlreadySetUp(AuthError):
    pass


class BadNewPassword(AuthError):
    pass


class BadSetupCode(AuthError):
    pass


class BadLimits(AuthError):
    pass


class WrongPassword(AuthError):
    what = "Wrong password."

    def __init__(self, wait_seconds: int) -> None:
        msg = self.what
        if wait_seconds:
            msg += f" Too many attempts: try again in {_wait_text(wait_seconds)}."
        super().__init__(msg)
        self.wait_seconds = wait_seconds  # 0 when this failure did not start a wait


class WrongCode(WrongPassword):
    # Also the answer when no code is turned on, so a guess cannot tell whether there is one to find.
    what = "Wrong recovery code, or none is turned on."


class LockedOut(AuthError):
    def __init__(self, wait_seconds: int) -> None:
        super().__init__(f"Too many attempts. Try again in {_wait_text(wait_seconds)}.")
        self.wait_seconds = wait_seconds


@dataclass(frozen=True)
class Status:
    password_set: bool
    logged_in: bool
    idle_seconds_left: int | None = None  # the three times are set only for a live session
    session_seconds_left: int | None = None
    idle_limit_seconds: int | None = None  # a tab cannot know this from the time left, and needs it after each request


@dataclass(frozen=True)
class Recovery:
    on: bool
    created_at: str | None  # None while it is off


@dataclass(frozen=True)
class Limits:
    idle_seconds: int  # without a request
    max_seconds: int  # from login, however busy


def clock() -> datetime:
    """Tests replace this."""
    return datetime.now(UTC)


def _now() -> datetime:
    return clock().astimezone(UTC).replace(microsecond=0)  # whole seconds: one text format in the DB


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _wait_text(seconds: int) -> str:
    return f"{seconds} seconds" if seconds < 120 else f"{math.ceil(seconds / 60)} minutes"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_key(token: str) -> str:
    """Names a session to the rest of the app without handing it the cookie value."""
    return _token_hash(token)


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r * p, dklen=32)


def _hash(secret: str) -> NewHash:
    salt = secrets.token_bytes(16)
    return NewHash(_scrypt(secret, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P).hex(), salt.hex(),
                   SCRYPT_N, SCRYPT_R, SCRYPT_P)


def _new_hash(password: str) -> NewHash:
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise BadNewPassword(f"Use {MIN_LENGTH} to {MAX_LENGTH} characters.")
    if password_strength.weak(password):
        raise BadNewPassword(WEAK_MESSAGE)
    leaked = breach_online.seen(password)
    if leaked:
        times = "once" if leaked == 1 else f"{leaked:,} times"
        raise BadNewPassword(f"That password has appeared {times} in known data breaches. Choose a different one.")
    return _hash(password)


def lock_seconds(failed_count: int) -> int:
    """The wait after `failed_count` failures in a row: none at first, then doubling up to the cap."""
    over = failed_count - config.LOGIN_FAILURES_BEFORE_WAIT
    if over < 0:
        return 0
    return min(config.LOGIN_WAIT_FIRST_SECONDS * 2 ** min(over, 30), config.LOGIN_WAIT_MAX_SECONDS)


def limits(conn: Connection) -> Limits:
    """The limits in force: what was saved on the Settings page, else the defaults."""
    saved = settings.get_all(conn)
    return Limits(saved.get(_IDLE_KEY, config.SESSION_IDLE_SECONDS), saved.get(_MAX_KEY, config.SESSION_MAX_SECONDS))


def _range_text(bounds: tuple[int, int], unit: int, name: str) -> str:
    return f"{bounds[0] // unit} to {bounds[1] // unit} {name}"


def set_limits(conn: Connection, idle_seconds: int, max_seconds: int) -> Limits:
    """Save both limits. They apply to the logins that are open too: the idle limit is read on each request, and
    each open login gets its absolute end again from when it began."""
    if not IDLE_BOUNDS[0] <= idle_seconds <= IDLE_BOUNDS[1]:
        raise BadLimits(f"The idle limit must be {_range_text(IDLE_BOUNDS, 60, 'minutes')}.")
    if not MAX_BOUNDS[0] <= max_seconds <= MAX_BOUNDS[1]:
        raise BadLimits(f"The absolute limit must be {_range_text(MAX_BOUNDS, 3600, 'hours')}.")
    with transaction(conn):
        settings.set_many(conn, {_IDLE_KEY: idle_seconds, _MAX_KEY: max_seconds})
        auth.set_session_expiry(conn, max_seconds)
    return Limits(idle_seconds, max_seconds)


def _credential(conn: Connection) -> Credential:
    cred = auth.get_credential(conn)
    if cred is None:
        raise NotSetUp("No password is set yet.")
    return cred


def _matches(secret: str, h: NewHash | None) -> bool:
    if h is None:
        _scrypt(secret, bytes(16), SCRYPT_N, SCRYPT_R, SCRYPT_P)  # takes as long as a real check, so timing does not say
        return False
    got = _scrypt(secret, bytes.fromhex(h.salt), h.scrypt_n, h.scrypt_r, h.scrypt_p)
    return hmac.compare_digest(got, bytes.fromhex(h.scrypt_hash))


def _what(wrong: type[WrongPassword]) -> str:
    return "recovery code" if wrong is WrongCode else "password"


def _attempt(conn: Connection, right: Callable[[Credential], bool], wrong: type[WrongPassword]) -> None:
    """Counts a failure unless `right`. A password and a recovery code share the count and the wait, so a code
    is no way round the lockout. While a wait is running nothing is checked.

    The attempt is counted as a failure, and the wait set, in one transaction *before* it is checked, and the count is
    cleared if it turns out right. Guesses that arrive together then queue for the write lock one at a time and
    each sees the others' count; counting after the check would let all of them pass the check first. The slow
    check itself runs outside the transaction."""
    with transaction(conn):
        cred, now = _credential(conn), _now()
        if cred.locked_until is not None:
            left = math.ceil((datetime.fromisoformat(cred.locked_until) - now).total_seconds())
            if left > 0:
                log.warning("%s attempt refused: locked out for %d more seconds", _what(wrong), left)
                raise LockedOut(left)
        wait = lock_seconds(auth.add_failure(conn))
        if wait:
            auth.set_lock(conn, _iso(now + timedelta(seconds=wait)))
    if right(cred):
        auth.clear_failures(conn)
        return
    log.warning("wrong %s%s", _what(wrong), f", locked out for {wait} seconds" if wait else "")
    raise wrong(wait)


def _verify(conn: Connection, password: str) -> None:
    """Check the password, counting a failure."""
    _attempt(conn, lambda cred: _matches(password, NewHash(cred.scrypt_hash, cred.salt, cred.scrypt_n,
                                                           cred.scrypt_r, cred.scrypt_p)), WrongPassword)


def check_password(conn: Connection, password: str) -> None:
    """For an action that needs the password again. A wrong one counts toward the same wait as a wrong login."""
    _verify(conn, password)


def _canonical_code(text: str) -> str:
    """What was typed or pasted, as the hashed form: the dashes and spaces are for reading, and case is not
    significant."""
    return "".join(text.split()).replace("-", "").upper()


def _start_session(conn: Connection) -> str:
    now, lim = _now(), limits(conn)
    auth.purge_sessions(conn, _iso(now), _iso(now - timedelta(seconds=lim.idle_seconds)))
    token = secrets.token_urlsafe(32)
    auth.create_session(conn, _token_hash(token), _iso(now), _iso(now + timedelta(seconds=lim.max_seconds)))
    return token


def status(conn: Connection, token: str | None) -> Status:
    """Asking counts as activity. The times left are read from what is stored, the same values that end the
    session, so a warning built on them is never early or late."""
    password_set = auth.get_credential(conn) is not None
    s = auth.get_session(conn, _token_hash(token)) if session_valid(conn, token) and token else None
    if s is None:
        return Status(password_set, False)
    now, lim = _now(), limits(conn)
    idle = lim.idle_seconds - int((now - datetime.fromisoformat(s.last_seen_at)).total_seconds())
    total = int((datetime.fromisoformat(s.expires_at) - now).total_seconds())
    return Status(password_set, True, max(idle, 0), max(total, 0), lim.idle_seconds)


# Whoever reaches a new install's setup page first would own it, and on a shared machine every local user can reach
# loopback. So setup needs a code that only the process knows and prints in the window it was started in. Kept in
# memory: a restart makes a new one, and nothing on disk or in a log holds it.
_setup_code: str | None = None


def open_setup(conn: Connection) -> str | None:
    """At startup: with no password set, make the one-time setup code and return it to be shown; None when set up."""
    global _setup_code
    if auth.get_credential(conn) is not None:
        _setup_code = None
        return None
    _setup_code = "-".join("".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(4))  # 80 bits
    return _setup_code


def announce_setup(code: str | None) -> None:
    """Show the setup code in the window the app was started in, and nowhere else."""
    if code is not None:
        print(f"\nFirst run. Open http://{config.HOST}:{config.PORT}/ and enter this setup code to choose your password:\n"
              f"    {code}\n", file=sys.stderr, flush=True)


def _code_ok(given: str) -> bool:
    if not config.SETUP_CODE_REQUIRED:
        return True
    return _setup_code is not None and hmac.compare_digest(_canonical_code(given), _canonical_code(_setup_code))


def setup(conn: Connection, password: str, code: str = "") -> str:
    """Set the first password and return a session token. Only while none is set, and with the setup code."""
    if auth.get_credential(conn) is not None:
        raise AlreadySetUp("A password is already set. Log in instead.")
    if not _code_ok(code):
        raise BadSetupCode("That setup code is not right. FinTrack printed it in the window where it was started.")
    hashed = _new_hash(password)
    if not auth.create_credential(conn, hashed, _iso(_now())):
        raise AlreadySetUp("A password is already set. Log in instead.")
    global _setup_code
    _setup_code = None
    log.info("password set; first session started")
    return _start_session(conn)


def login(conn: Connection, password: str) -> str:
    _verify(conn, password)
    log.info("login ok")
    return _start_session(conn)


def logout(conn: Connection, token: str | None) -> None:
    if token:
        auth.delete_session(conn, _token_hash(token))
        log.info("logout")


def change_password(conn: Connection, token: str, current: str, new: str) -> None:
    """Needs the current password; ends every other session. A bad new password costs no attempt."""
    h = _new_hash(new)
    _verify(conn, current)
    auth.replace_credential(conn, h, _iso(_now()), keep_token_hash=_token_hash(token))
    log.info("password changed; other sessions ended")


def reset_password(conn: Connection, new: str) -> None:
    """The way back from a forgotten password (app.tools.reset_password): no current password needed, so
    it is for someone at this machine only. Ends every session and clears any lockout."""
    h = _new_hash(new)
    _credential(conn)
    auth.replace_credential(conn, h, _iso(_now()), keep_token_hash=None)
    log.warning("password reset from the command line; every session ended")


def password_changed_at(conn: Connection) -> str | None:
    return auth.password_changed_at(conn)


def recovery(conn: Connection) -> Recovery:
    created = auth.recovery_created_at(conn)
    return Recovery(created is not None, created)


def turn_on_recovery(conn: Connection, password: str) -> str:
    """Needs the password, and counts a wrong one like a failed login. Returns the code, which is not kept: only
    its hash is, so this is the one time it can be read. Turning it on again replaces the code."""
    _verify(conn, password)
    code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_GROUPS * _CODE_GROUP_SIZE))
    auth.set_recovery(conn, _hash(code), _iso(_now()))
    log.info("recovery code turned on")
    size = _CODE_GROUP_SIZE
    return "-".join(code[i:i + size] for i in range(0, len(code), size))


def use_recovery(conn: Connection, code: str, new: str) -> None:
    """Sets a new password with the recovery code, for someone who cannot log in. A wrong code counts like a wrong
    password. A right one is used up and ends every session, this one included: there is none, the person logs in
    with the new password. A bad new password costs no attempt and leaves the code unused."""
    h = _new_hash(new)
    _attempt(conn, lambda _: _matches(_canonical_code(code), auth.get_recovery(conn)), WrongCode)
    with transaction(conn):
        auth.replace_credential(conn, h, _iso(_now()), keep_token_hash=None)
        auth.clear_recovery(conn)
    log.warning("password reset with the recovery code; every session ended")


def turn_off_recovery(conn: Connection) -> None:
    """Deletes the hash, so the code stops working."""
    auth.clear_recovery(conn)
    log.info("recovery code turned off")


def session_valid(conn: Connection, token: str | None) -> bool:
    """True for a live session, which counts as activity. An expired one is deleted."""
    if not token:
        return False
    s = auth.get_session(conn, _token_hash(token))
    if s is None:
        return False
    now, last = _now(), datetime.fromisoformat(s.last_seen_at)
    if now >= datetime.fromisoformat(s.expires_at) or now - last >= timedelta(seconds=limits(conn).idle_seconds):
        auth.delete_session(conn, s.token_hash)
        return False
    if now - last >= _TOUCH_EVERY:
        auth.touch_session(conn, s.id, _iso(now))
    return True

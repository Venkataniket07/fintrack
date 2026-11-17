"""The online check of a new password against the Have I Been Pwned list, the one network call FinTrack makes.

Only the first 5 characters of the password's SHA-1 go out. The service answers with every hash that starts the same
(about a thousand), and the match is made here, so neither the password nor its full hash leaves the machine. The
answer is padded so its size does not say how many matched. The request carries no cookie, address or name for the
user: just "FinTrack" as the client.

It only adds to the local list (`password_strength`). Anything that goes wrong (no network, a timeout, a refusal, an
answer that is not a range) means "could not check": the password is judged by the local rules alone, and the network
is left alone for `PAUSE_SECONDS`, so an offline machine pays the timeout once, not on every attempt."""

import hashlib
import http.client
import logging
import re
import ssl
import time
import urllib.request
from urllib.error import HTTPError

from app import config

log = logging.getLogger(__name__)

URL = "https://api.pwnedpasswords.com/range/"
TIMEOUT_SECONDS = 3.0  # each connect or read
TOTAL_SECONDS = 6.0  # the whole answer
PAUSE_SECONDS = 300.0
MAX_ANSWER_BYTES = 2 * 1024 * 1024  # a range is about 40 KB; this stops a hostile answer from filling memory
_LINE = re.compile(r"([0-9A-F]{35}):(\d{1,12})")

_clock = time.monotonic  # tests replace this
_down_until = 0.0


class _Refuse(urllib.request.HTTPRedirectHandler):
    """The service does not redirect; one that did would send the prefix somewhere else."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def _fetch(prefix: str) -> str:
    """The service's answer for a 5-character hash prefix. Tests replace this."""
    request = urllib.request.Request(URL + prefix, headers={"User-Agent": "FinTrack", "Add-Padding": "true"})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ssl.create_default_context()), _Refuse)
    deadline = time.monotonic() + TOTAL_SECONDS  # the socket timeout is per read, so a trickle could go on for ever
    body = b""
    with opener.open(request, timeout=TIMEOUT_SECONDS) as answer:
        while chunk := answer.read(16384):
            body += chunk
            if len(body) > MAX_ANSWER_BYTES:
                raise ValueError("the answer is too large")
            if time.monotonic() > deadline:
                raise TimeoutError("the answer is too slow")
    return body.decode("ascii")


def _count(answer: str, suffix: str) -> int:
    """How many times `suffix` is in the answer. A line that is not `SUFFIX:COUNT`, or no line at all, is no range."""
    lines = answer.split()
    if not lines:
        raise ValueError("the answer is empty")
    found = 0
    for line in lines:
        m = _LINE.fullmatch(line)
        if m is None:
            raise ValueError("the answer is not a hash range")
        if m.group(1) == suffix:
            found = int(m.group(2))  # padding rows carry a count of 0
    return found


def seen(password: str) -> int | None:
    """How many times the password appears in known breaches (0: not found), or None when it could not be checked."""
    global _down_until
    if config.BREACH_CHECK == "off" or _clock() < _down_until:
        return None
    digest = hashlib.sha1(password.encode("utf-8", "surrogatepass"), usedforsecurity=False).hexdigest().upper()
    try:
        return _count(_fetch(digest[:5]), digest[5:])
    except (OSError, ValueError, http.client.HTTPException) as e:
        _down_until = _clock() + PAUSE_SECONDS
        reason = f"HTTP {e.code}" if isinstance(e, HTTPError) else type(e).__name__
        log.warning("The online password check is unavailable (%s); using the local list only for the next %d minutes.",
                    reason, PAUSE_SECONDS // 60)
        return None

"""The online password check. No test reaches the real service: the fetch is replaced, or points at a server on this
machine. All data is invented."""

import hashlib
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app import breach_online, config

PASSWORD = "an invented pass phrase 42"
DIGEST = hashlib.sha1(PASSWORD.encode()).hexdigest().upper()
PREFIX, SUFFIX = DIGEST[:5], DIGEST[5:]
OTHER = "0" * 35


def answer(*rows: str) -> str:
    return "\r\n".join(rows) + "\r\n"


class Network:
    """Stands in for the service: records the prefixes asked for and gives the next scripted reply."""

    def __init__(self, reply: str | Exception) -> None:
        self.reply, self.asked = reply, []

    def __call__(self, prefix: str) -> str:
        self.asked.append(prefix)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def online(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "BREACH_CHECK", "auto")
    now = [1000.0]
    monkeypatch.setattr(breach_online, "_clock", lambda: now[0])

    class Online:
        def __init__(self) -> None:
            self.now = now

        def __call__(self, reply: str | Exception) -> Network:
            net = Network(reply)
            monkeypatch.setattr(breach_online, "_fetch", net)
            return net

    return Online()


def test_the_count_of_a_listed_password_is_returned(online) -> None:
    net = online(answer(f"{OTHER}:7", f"{SUFFIX}:1234", f"{'1' * 35}:0"))
    assert breach_online.seen(PASSWORD) == 1234
    assert net.asked == [PREFIX]


def test_a_password_not_in_the_range_is_zero(online) -> None:
    online(answer(f"{OTHER}:7", f"{'1' * 35}:3"))
    assert breach_online.seen(PASSWORD) == 0


def test_a_padding_row_for_the_password_does_not_count(online) -> None:
    online(answer(f"{SUFFIX}:0", f"{OTHER}:9"))
    assert breach_online.seen(PASSWORD) == 0


def test_only_five_hex_characters_of_the_hash_are_sent(online) -> None:
    net = online(answer(f"{OTHER}:1"))
    breach_online.seen(PASSWORD)
    assert len(net.asked[0]) == 5 and DIGEST.startswith(net.asked[0])
    assert SUFFIX not in net.asked[0] and PASSWORD not in net.asked[0]


def test_off_never_goes_online(online, monkeypatch: pytest.MonkeyPatch) -> None:
    net = online(answer(f"{SUFFIX}:5"))
    monkeypatch.setattr(config, "BREACH_CHECK", "off")
    assert breach_online.seen(PASSWORD) is None
    assert net.asked == []


@pytest.mark.parametrize("reply", [
    OSError("no route"), TimeoutError("slow"), ConnectionResetError(), ValueError("too large"),
    "", "<html>blocked by a proxy</html>", f"{SUFFIX}:abc", f"{SUFFIX.lower()}:5", f"{SUFFIX}:5\r\nnot a row",
])
def test_anything_that_goes_wrong_means_could_not_check(online, reply) -> None:
    online(reply)
    assert breach_online.seen(PASSWORD) is None


def test_after_a_failure_the_network_is_left_alone_for_a_while(online, caplog: pytest.LogCaptureFixture) -> None:
    net = online(OSError("offline"))
    with caplog.at_level(logging.WARNING, logger="app.breach_online"):
        assert breach_online.seen(PASSWORD) is None
    assert "unavailable (OSError)" in caplog.text and PASSWORD not in caplog.text and PREFIX not in caplog.text
    online.now[0] += breach_online.PAUSE_SECONDS - 1
    assert breach_online.seen("another invented one 99") is None
    assert len(net.asked) == 1
    online.now[0] += 2
    net.reply = answer(f"{SUFFIX}:3")
    assert breach_online.seen(PASSWORD) == 3
    assert len(net.asked) == 2


def test_a_good_answer_does_not_start_a_pause(online) -> None:
    net = online(answer(f"{OTHER}:1"))
    breach_online.seen(PASSWORD)
    breach_online.seen(PASSWORD)
    assert len(net.asked) == 2


def test_a_password_that_is_not_valid_unicode_text_is_hashed_not_refused(online) -> None:
    online(answer(f"{OTHER}:1"))
    assert breach_online.seen("lone surrogate \ud800 in the text") == 0


class Service(BaseHTTPRequestHandler):
    seen: list[tuple[str, dict[str, str]]] = []
    mode = "ok"

    def do_GET(self) -> None:
        Service.seen.append((self.path, dict(self.headers)))
        if Service.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()
            return
        body = b"X" * (breach_online.MAX_ANSWER_BYTES + 1) if Service.mode == "big" else b"%s:2\r\n" % SUFFIX.encode()
        self.send_response(500 if Service.mode == "error" else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def local_service(monkeypatch: pytest.MonkeyPatch):
    """The real fetch against a server on this machine, in place of the service."""
    Service.seen, Service.mode = [], "ok"
    server = HTTPServer(("127.0.0.1", 0), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(breach_online, "URL", f"http://127.0.0.1:{server.server_port}/range/")
    yield Service
    server.shutdown()
    server.server_close()


def test_the_request_has_the_prefix_alone_and_names_only_the_client(local_service) -> None:
    assert breach_online._fetch(PREFIX) == f"{SUFFIX}:2\r\n"
    (path, headers), = local_service.seen
    assert path == f"/range/{PREFIX}"
    assert headers["User-Agent"] == "FinTrack" and headers["Add-Padding"] == "true"
    assert "Cookie" not in headers and "Authorization" not in headers


def test_an_answer_that_trickles_in_is_cut_off(local_service, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(breach_online, "TOTAL_SECONDS", -1.0)
    with pytest.raises(TimeoutError):
        breach_online._fetch(PREFIX)


@pytest.mark.parametrize("mode", ["redirect", "error", "big"])
def test_a_redirect_an_error_or_a_huge_answer_is_not_taken(local_service, mode: str) -> None:
    local_service.mode = mode
    with pytest.raises((OSError, ValueError)):
        breach_online._fetch(PREFIX)
    assert len(local_service.seen) == 1  # the redirect was not followed

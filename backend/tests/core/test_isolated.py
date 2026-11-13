"""The runner that reads untrusted files in a child process it can kill. Each test starts a real child (about
two seconds, mostly imports), so the set is small."""

import subprocess
import sys
import threading
import time
from pathlib import Path

import pandas as pd
import pytest

from app import config, isolated, parsers
from tests.core import isolated_targets as t

MB = 1024 * 1024


def alive(pid: int) -> bool:
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    import os

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def run(fn, args=(), *, timeout=60.0, memory=1024 * MB, **kw):
    return isolated.run(fn, args, timeout=timeout, memory=memory, **kw)


def test_the_result_comes_back() -> None:
    assert run(t.add, (2, 3)) == 5


def test_a_frame_comes_back_with_its_attributes() -> None:
    df = run(t.frame)
    assert isinstance(df, pd.DataFrame) and list(df["x"]) == [1, 2]
    assert df.attrs["bank"] == "HDFC"


def test_an_error_the_file_caused_arrives_as_itself() -> None:
    with pytest.raises(parsers.PasswordRequired):
        run(t.need_password)
    with pytest.raises(parsers.TooManyPages) as e:
        run(t.too_many)
    assert (e.value.pages, e.value.limit) == (600, 500)


def test_an_error_that_cannot_cross_arrives_as_a_failure_with_its_name() -> None:
    with pytest.raises(isolated.ChildFailed, match="Odd"):
        run(t.odd)


def test_a_child_that_dies_is_reported_not_waited_for() -> None:
    with pytest.raises(isolated.ChildDied):
        run(t.die)


def test_a_child_that_runs_too_long_is_killed(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    started = time.monotonic()
    with pytest.raises(isolated.TimedOut):
        run(t.sleep_forever, (str(pid_file),), timeout=4)
    assert time.monotonic() - started < 15
    assert not alive(int(pid_file.read_text()))


def test_a_child_that_stops_reporting_is_killed_though_the_deadline_is_far() -> None:
    with pytest.raises(isolated.TimedOut):
        run(t.one_step_then_sleep, timeout=120, idle=4, on_progress=lambda *_: None)


def test_progress_is_relayed_in_order() -> None:
    seen: list[tuple[int, int]] = []
    assert run(t.steps, on_progress=lambda done, total: seen.append((done, total))) == "done"
    assert seen == [(1, 3), (3, 3)]


def test_a_child_that_asks_for_too_much_memory_is_stopped() -> None:
    assert run(t.hog, (20,), memory=400 * MB) == 20 * MB
    with pytest.raises(isolated.OutOfMemory):
        run(t.hog, (900,), memory=400 * MB)


def test_a_disconnect_kills_the_child(tmp_path: Path) -> None:
    pid_file = tmp_path / "pid"
    cancel = threading.Event()

    def gone() -> None:
        while not pid_file.exists():
            time.sleep(0.05)
        cancel.set()

    threading.Thread(target=gone, daemon=True).start()
    with pytest.raises(isolated.Cancelled):
        run(t.sleep_forever, (str(pid_file),), cancel=cancel)
    assert not alive(int(pid_file.read_text()))


def test_only_so_many_children_run_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PARSE_MAX_CONCURRENT", 1)
    first: list[str] = []
    worker = threading.Thread(target=lambda: first.append(run(t.pause, (6,))))
    worker.start()
    deadline = time.monotonic() + 20
    while isolated.running() == 0 and time.monotonic() < deadline:
        time.sleep(0.02)
    with pytest.raises(isolated.Busy):
        run(t.add, (1, 1))
    worker.join()
    assert first == ["late"]
    assert run(t.add, (1, 1)) == 2  # the slot is free again

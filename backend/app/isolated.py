"""Run a function on untrusted input in a child process that can be stopped.

A library that reads a hostile file can run for ever or take all the memory, and nothing inside the process
can stop it: some PDF fonts expand one entry at a time with no limit. So the read happens in a spawned child
with a memory ceiling, and the parent kills it at a deadline, when its owner gives up, or when it stops
reporting. The ceiling is a Windows job object, which also kills the child if the server dies, or
`RLIMIT_AS` elsewhere.

The function, its arguments and its result must pickle. An exception from the function is re-raised here as
itself when it can be rebuilt from its arguments, and as `ChildFailed` (its class name only) when it cannot.
"""

import pickle
import sys
import threading
import time
from collections.abc import Callable
from multiprocessing import get_context
from multiprocessing.connection import Connection
from typing import Any

from app import config


class Isolated(Exception):
    """Base of what the runner itself reports, as against what the function raised."""


class TimedOut(Isolated):
    pass


class OutOfMemory(Isolated):
    pass


class Cancelled(Isolated):
    pass


class ChildDied(Isolated):
    pass


class ChildFailed(Isolated):
    pass


class Busy(Isolated):
    pass


_lock = threading.Lock()
_running = 0


def running() -> int:
    with _lock:
        return _running


def _portable(e: BaseException) -> BaseException:
    try:
        return pickle.loads(pickle.dumps(e))
    except Exception:
        return ChildFailed(type(e).__name__)


def _limit_memory(memory: int) -> None:
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))


def _child(conn: Connection, fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], memory: int,
           report: bool) -> None:
    try:
        _limit_memory(memory)
        if report:
            kwargs = {**kwargs, "progress": lambda done, total: conn.send(("progress", done, total))}
        conn.send(("ok", fn(*args, **kwargs)))
    except MemoryError:
        _try_send(conn, ("memory",))
    except BaseException as e:
        _try_send(conn, ("raised", _portable(e)))
    finally:
        conn.close()


def _try_send(conn: Connection, message: tuple[Any, ...]) -> None:
    try:
        conn.send(message)
    except Exception:
        pass  # the parent sees the pipe close and reports a dead child


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as wt

    _PROCESS_MEMORY, _KILL_ON_CLOSE = 0x100, 0x2000
    _SET_QUOTA, _TERMINATE = 0x0100, 0x0001

    class _Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]

    class _Extended(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", ctypes.c_uint64 * 6),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    def _confine(pid: int, memory: int) -> Callable[[], None]:
        """Put the child in a job object that caps its memory and kills it when the job handle closes. Returns
        the function that closes the handle."""
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wt.HANDLE
        k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
        k32.OpenProcess.restype = wt.HANDLE
        k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
        k32.CloseHandle.argtypes = [wt.HANDLE]
        job = k32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObject failed")
        proc = None
        try:
            info = _Extended()
            info.BasicLimitInformation.LimitFlags = _PROCESS_MEMORY | _KILL_ON_CLOSE
            info.ProcessMemoryLimit = memory
            if not k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
            proc = k32.OpenProcess(_SET_QUOTA | _TERMINATE, False, pid)
            if not proc or not k32.AssignProcessToJobObject(job, proc):
                raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")
        except BaseException:
            k32.CloseHandle(job)
            raise
        finally:
            if proc:
                k32.CloseHandle(proc)
        return lambda: k32.CloseHandle(job)
else:
    def _confine(pid: int, memory: int) -> Callable[[], None]:
        return lambda: None  # the child set RLIMIT_AS on itself


def run(fn: Callable[..., Any], args: tuple[Any, ...] = (), kwargs: dict[str, Any] | None = None, *,
        timeout: float, memory: int, idle: float | None = None, cancel: threading.Event | None = None,
        on_progress: Callable[[int, int], None] | None = None) -> Any:
    """`fn(*args, **kwargs)` in a child. With `on_progress`, `fn` also takes `progress(done, total)`, and each
    call reaches `on_progress` here. `timeout` is for the whole run and `idle` for the time between reports;
    `cancel` set by another thread kills the child at once. Raises `Busy` at once when `config.PARSE_MAX_CONCURRENT`
    children are alive."""
    global _running
    with _lock:
        if _running >= config.PARSE_MAX_CONCURRENT:
            raise Busy("too many reads at once")
        _running += 1
    try:
        return _supervise(fn, args, kwargs or {}, timeout, memory, idle, cancel, on_progress)
    finally:
        with _lock:
            _running -= 1


def _supervise(fn: Callable[..., Any], args: tuple[Any, ...], kwargs: dict[str, Any], timeout: float, memory: int,
               idle: float | None, cancel: threading.Event | None, on_progress: Callable[[int, int], None] | None) -> Any:
    ctx = get_context("spawn")
    receive, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_child, args=(send, fn, args, kwargs, memory, on_progress is not None), daemon=True)
    release: Callable[[], None] = lambda: None
    try:
        child.start()
        send.close()
        try:
            release = _confine(child.pid or 0, memory)
        except OSError as e:
            raise ChildDied(f"could not confine the child: {e}") from e
        started = last = time.monotonic()
        while True:
            now = time.monotonic()
            if cancel is not None and cancel.is_set():
                raise Cancelled("the caller went away")
            if now - started > timeout or (idle is not None and now - last > idle):
                raise TimedOut("the read took too long")
            if not receive.poll(0.1):
                if not child.is_alive() and not receive.poll(0):
                    raise ChildDied("the child ended without an answer")
                continue
            try:
                message = receive.recv()
            except (EOFError, OSError) as e:
                raise ChildDied("the child ended without an answer") from e
            last = time.monotonic()
            kind = message[0]
            if kind == "progress":
                if on_progress is not None:
                    on_progress(message[1], message[2])
            elif kind == "ok":
                return message[1]
            elif kind == "memory":
                raise OutOfMemory("the read needed more memory than it may have")
            else:
                raise message[1]
    finally:
        if child.is_alive():
            child.kill()
        child.join(10)
        receive.close()
        release()

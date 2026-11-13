"""One process serves a database.

Held previews, background jobs and the loaded rules live in the memory of the process that made them, so a
second worker would answer 410 to a preview the first one holds, and two processes migrating a new database at
once can fail. Nothing in uvicorn stops `--workers 2`, so the app takes an exclusive lock on a file beside the
database at startup and a second process refuses to start. The operating system drops the lock when its holder
ends, however it ends.
"""

import os
import sys


class AlreadyServing(RuntimeError):
    pass


class Held:
    def __init__(self, fd: int | None) -> None:
        self._fd = fd

    def release(self) -> None:
        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        try:
            _unlock(fd)
        finally:
            os.close(fd)


if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


def acquire(db_path: str) -> Held:
    """Take the lock for the database at `db_path`, or raise `AlreadyServing`."""
    if db_path == ":memory:":
        return Held(None)
    fd = os.open(f"{db_path}-lock", os.O_RDWR | os.O_CREAT)
    try:
        _lock(fd)
    except OSError:
        os.close(fd)
        raise AlreadyServing(
            f"Another FinTrack process is already serving {db_path}. Run one worker only "
            "(held previews, background reads and the loaded rules live in the memory of one process).") from None
    return Held(fd)

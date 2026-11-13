"""Functions the isolated child runs in the tests. They live in their own module so the child can import them."""

import os
import time
from pathlib import Path

import pandas as pd

from app import parsers


def add(a: int, b: int) -> int:
    return a + b


def frame() -> pd.DataFrame:
    df = pd.DataFrame({"x": [1, 2]})
    df.attrs["bank"] = "HDFC"
    return df


def sleep_forever(pid_file: str) -> None:
    Path(pid_file).write_text(str(os.getpid()))
    time.sleep(600)


def hog(megabytes: int) -> int:
    return len(bytearray(megabytes * 1024 * 1024))


def steps(progress) -> str:
    progress(1, 3)
    progress(3, 3)
    return "done"


def one_step_then_sleep(progress) -> None:
    progress(1, 9)
    time.sleep(600)


def die() -> None:
    os._exit(3)


def need_password() -> None:
    raise parsers.PasswordRequired("locked")


def too_many() -> None:
    raise parsers.TooManyPages(600, 500)


class Odd(Exception):
    def __init__(self, a: int, b: int) -> None:  # args would be (a + b,): cannot be rebuilt from them
        super().__init__(a + b)


def odd() -> None:
    raise Odd(1, 2)


def pause(seconds: float) -> str:
    time.sleep(seconds)
    return "late"

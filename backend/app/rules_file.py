"""Loading a hand-edited rules file without ever stopping the app: the rules, or the problem with its line.

A file's own parser raises RulesFileError (with the line when it knows it); `read_rules` turns that, and
anything else that goes wrong with the file, into a FileProblem the caller can show.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


class RulesFileError(ValueError):
    """A rules file is unreadable or breaks one of its rules. `line` is 1-based, or None when the
    problem belongs to the file as a whole."""

    def __init__(self, source: str, detail: str, line: int | None = None) -> None:
        super().__init__(f"{source}: {detail}")
        self.source, self.detail, self.line = source, detail, line


@dataclass(frozen=True)
class FileProblem:
    source: str  # the file's name
    detail: str
    line: int | None

    def text(self) -> str:
        where = f" on line {self.line}" if self.line else ""
        return f"{self.source} has a problem{where}: {self.detail}"


def read_rules[T](path: Path, parse: Callable[[str, str], T]) -> T | FileProblem:
    """`parse(text, file name)` of the file, or why it cannot be used."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return FileProblem(path.name, "file not found", None)
    except UnicodeDecodeError:
        return FileProblem(path.name, "cannot be read: it is not UTF-8 text", None)
    except OSError as e:
        return FileProblem(path.name, f"cannot be read ({type(e).__name__})", None)
    try:
        return parse(text, path.name)
    except RulesFileError as e:
        return FileProblem(e.source, e.detail, e.line)
    except Exception as e:  # a hand-edited file must never be the reason the app does not start
        return FileProblem(path.name, f"could not be checked ({type(e).__name__})", None)

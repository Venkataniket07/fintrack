"""Who does a piece of background work: the flag that stages the move from the old way to the job queue.

`jobs_rules_apply`: applying, resuming and undoing a ruleset's move of the stored rows, `request` (in the request that asked)
or `jobs`. Each is saved as the position of its mode, and an environment variable, when set, wins over the saved choice."""

from dataclasses import dataclass

from app import config
from app.repo import settings
from app.repo.db import Connection


@dataclass(frozen=True)
class Flag:
    key: str
    modes: tuple[str, ...]  # the integer saved for each is its position here; the first is the default

    @property
    def env(self) -> str | None:
        return getattr(config, self.key.upper(), None)


RULES_APPLY = Flag("jobs_rules_apply", ("request", "jobs"))
FLAGS = (RULES_APPLY,)


def mode(conn: Connection, flag: Flag = RULES_APPLY) -> str:
    """The environment's choice if there is one, else the saved one; the default when neither is set or the saved number is
    not one this version knows."""
    if flag.env is not None:
        return flag.env
    saved = settings.get_all(conn).get(flag.key, 0)
    return flag.modes[saved] if 0 <= saved < len(flag.modes) else flag.modes[0]


def set_mode(conn: Connection, to: str, flag: Flag = RULES_APPLY) -> None:
    if to not in flag.modes:
        raise ValueError(f"mode must be one of {', '.join(flag.modes)}")
    settings.set_many(conn, {flag.key: flag.modes.index(to)})

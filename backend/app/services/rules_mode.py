"""Which engine categorises: the flag that stages the move from categories.yaml to the stored ruleset."""

from app import config
from app.repo import rules as rules_repo
from app.repo import settings
from app.repo.db import Connection

KEY = "rules_engine"
MODES = ("legacy", "shadow", "db")  # the integer saved for each is its position here


def mode(conn: Connection) -> str:
    """The environment's choice if there is one, else the saved one; legacy when neither is set or the saved number is
    not one this version knows."""
    if config.RULES_ENGINE is not None:
        return config.RULES_ENGINE
    saved = settings.get_all(conn).get(KEY, 0)
    return MODES[saved] if 0 <= saved < len(MODES) else "legacy"


def set_mode(conn: Connection, to: str) -> None:
    """Save the choice. `db` needs a ruleset to be active: with none, nothing would categorise."""
    if to not in MODES:
        raise ValueError(f"mode must be one of {', '.join(MODES)}")
    if to == "db" and rules_repo.active_info(conn) is None:
        raise ValueError("no ruleset is active; run app.tools.rules_import first")
    settings.set_many(conn, {KEY: MODES.index(to)})

"""What waits for a decision, for the sidebar. Counts only; a suggestion is never applied by being counted."""

from dataclasses import dataclass

from app.repo import recurring, transfers
from app.repo.db import Connection


@dataclass(frozen=True)
class Waiting:
    recurring: int  # series suggested and not yet confirmed or dismissed
    transfers: int  # transfers suggested and not yet confirmed or rejected


def counts(conn: Connection) -> Waiting:
    return Waiting(recurring=recurring.count_series(conn, "suggested"),
                   transfers=transfers.link_counts(conn)["suggested"])

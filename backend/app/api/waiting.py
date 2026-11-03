from fastapi import APIRouter
from pydantic import BaseModel

from app.api.deps import Conn
from app.services import waiting as service

router = APIRouter(prefix="/api/waiting", tags=["waiting"])


class WaitingOut(BaseModel):
    recurring: int  # suggested recurring series not yet confirmed
    transfers: int  # suggested transfers not yet confirmed
    people: int  # payees offered for a merge and not kept apart


@router.get("", response_model=WaitingOut)
def waiting(conn: Conn) -> WaitingOut:
    """How many suggestions wait for a decision, for the sidebar."""
    w = service.counts(conn)
    return WaitingOut(recurring=w.recurring, transfers=w.transfers, people=w.people)

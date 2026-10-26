from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import Conn
from app.services import recurring as service  # importing it registers the detector's import and undo hooks
from app.services.recurring import SeriesError, SeriesView

router = APIRouter(prefix="/api/recurring", tags=["recurring"])


class SeriesOut(BaseModel):
    id: int
    account_id: int
    account_name: str
    party_id: int
    party_name: str
    direction: str  # debit | credit
    cadence: str  # weekly | monthly | quarterly | half_yearly | yearly
    due_day: int | None  # fixed-day debits; 29..31 mean the month's last day when shorter
    expected_amount_paise: int
    status: str  # suggested | confirmed | dismissed
    occurrences: int
    first_date: str | None
    last_date: str | None
    next_due: str | None  # the first expected date not yet missed; the day is only a guess when due_day is null
    missed: int  # payments due since the last one that did not come
    drift_paise: int | None  # a newer payment at another amount, minus the expected amount
    drift_date: str | None


class SeriesListOut(BaseModel):
    items: list[SeriesOut]


def _out(v: SeriesView) -> SeriesOut:
    s = v.series
    return SeriesOut(
        id=s.id, account_id=s.account_id, account_name=s.account_name, party_id=s.party_id, party_name=s.party_name,
        direction=s.direction, cadence=s.cadence, due_day=s.due_day, expected_amount_paise=s.expected_amount_paise,
        status=s.status, occurrences=s.occurrences, first_date=s.first_date, last_date=s.last_date,
        next_due=v.next_due, missed=v.missed, drift_paise=v.drift_paise, drift_date=v.drift_date)


def _refuse(e: SeriesError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)})


@router.get("", response_model=SeriesListOut)
def list_series(conn: Conn, status: Literal["suggested", "confirmed", "dismissed"] | None = None) -> SeriesListOut:
    """Suggestions first, then confirmed, then dismissed; or the series of one status."""
    return SeriesListOut(items=[_out(v) for v in service.listing(conn, status)])


@router.post("/{series_id}/confirm", response_model=SeriesOut)
def confirm_series(series_id: int, conn: Conn) -> SeriesOut:
    try:
        return _out(service.decide(conn, series_id, "confirmed"))
    except SeriesError as e:
        raise _refuse(e) from None


@router.post("/{series_id}/dismiss", response_model=SeriesOut)
def dismiss_series(series_id: int, conn: Conn) -> SeriesOut:
    """It is kept, so the detector does not suggest it again."""
    try:
        return _out(service.decide(conn, series_id, "dismissed"))
    except SeriesError as e:
        raise _refuse(e) from None

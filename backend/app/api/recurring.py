from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import MAX_OFFSET, Conn
from app.recurring import State
from app.services import recurring as service  # importing it registers the detector's import and undo hooks
from app.services.recurring import SeriesError, SeriesView

router = APIRouter(prefix="/api/recurring", tags=["recurring"])
MAX_PAGE = 500


class ExpectedOut(BaseModel):
    date: str  # ISO: the last payment, or the day an expected one is due (a guess when due_day is null)
    state: State


class ReasonOut(BaseModel):
    points: int
    text: str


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
    missed: int  # payments due since the last one that did not come, whether or not a statement covers the date
    drift_paise: int | None  # a newer payment at another amount, minus the expected amount
    drift_date: str | None
    expected: list[ExpectedOut]  # the last payment (paid), then each expected one; empty for a dismissed series
    score: int | None  # 0 to 100: how much it looks like a real recurring payment; null for a dismissed series
    reasons: list[ReasonOut]  # the points the score adds up from; empty for a dismissed series
    invest: bool  # most of its rows are in an investment category (a SIP)


class SeriesListOut(BaseModel):
    items: list[SeriesOut]
    total: int  # how many series there are in all (of the status asked for), so a page can say it is not everything


class FoundOut(BaseModel):
    added: int  # new suggestions
    kept: int  # suggestions already there, refreshed
    removed: int  # suggestions the rows no longer support


def _out(v: SeriesView) -> SeriesOut:
    s = v.series
    return SeriesOut(
        id=s.id, account_id=s.account_id, account_name=s.account_name, party_id=s.party_id, party_name=s.party_name,
        direction=s.direction, cadence=s.cadence, due_day=s.due_day, expected_amount_paise=s.expected_amount_paise,
        status=s.status, occurrences=s.occurrences, first_date=s.first_date, last_date=s.last_date,
        next_due=v.next_due, missed=v.missed, drift_paise=v.drift_paise, drift_date=v.drift_date,
        expected=[ExpectedOut(date=o.date, state=o.state) for o in v.expected],
        score=v.score, reasons=[ReasonOut(points=r.points, text=r.text) for r in v.reasons], invest=v.invest)


def _refuse(e: SeriesError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)})


@router.get("", response_model=SeriesListOut)
def list_series(
    conn: Conn,
    status: Literal["suggested", "confirmed", "dismissed"] | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = MAX_PAGE,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> SeriesListOut:
    """Suggestions first, then confirmed, then dismissed; or the series of one status. At most `limit` (500) are
    worked out and returned; `total` says how many there are."""
    return SeriesListOut(items=[_out(v) for v in service.listing(conn, status, limit, offset)],
                         total=service.total(conn, status))


@router.post("/find", response_model=FoundOut)
def find_series(conn: Conn) -> FoundOut:
    """Look for repeating payments again among the rows imported so far. It suggests and never confirms."""
    r = service.run_detector(conn)
    return FoundOut(added=r.added, kept=r.kept, removed=r.removed)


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

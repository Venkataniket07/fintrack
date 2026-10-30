from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict

from app.api.deps import Conn
from app.repo.parties import Person
from app.services import people as service
from app.services.people import PersonError

router = APIRouter(prefix="/api/people", tags=["people"])


class PersonOut(BaseModel):
    id: int
    name: str
    count: int  # rows given to this person, or whose payee it is


class PeopleOut(BaseModel):
    items: list[PersonOut]


class LinkRowOut(BaseModel):
    id: int
    payee_id: int
    payee_name: str
    txn_date: str  # ISO date
    direction: str  # debit | credit
    amount_paise: int
    narration: str
    person_id: int | None  # the person the row has now
    person_name: str | None
    hand_set: bool  # the user chose this row's person (even "nobody"); a save skips it


class LinkRowsOut(BaseModel):
    items: list[LinkRowOut]


class PersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


def _out(p: Person) -> PersonOut:
    return PersonOut(id=p.id, name=p.name, count=p.count)


@router.get("", response_model=PeopleOut)
def list_people(conn: Conn) -> PeopleOut:
    """The persons a row can be given, by name."""
    return PeopleOut(items=[_out(p) for p in service.people(conn)])


@router.get("/link-rows", response_model=LinkRowsOut)
def link_rows(payee: Annotated[list[int], Query()], conn: Conn) -> LinkRowsOut:
    """The rows of the chosen payees, newest first, to tick on the link screen. Changes nothing."""
    try:
        rows = service.rows_to_tick(conn, payee)
    except PersonError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)}) from None
    return LinkRowsOut(items=[
        LinkRowOut(id=t.row.id, payee_id=t.row.payee_id, payee_name=t.row.payee_name, txn_date=t.row.txn_date,
                   direction=t.row.direction, amount_paise=t.row.amount_paise, narration=t.row.narration,
                   person_id=t.row.person_id, person_name=t.row.person_name, hand_set=t.hand_set) for t in rows])


@router.post("", response_model=PersonOut, status_code=201)
def add_person(body: PersonIn, conn: Conn, response: Response) -> PersonOut:
    """Add a person. A name already there (any case) returns that person with 200, so a person is never
    added twice."""
    try:
        p, created = service.add(conn, body.name)
    except PersonError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)}) from None
    if not created:
        response.status_code = 200
    return _out(p)

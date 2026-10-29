from fastapi import APIRouter, HTTPException, Response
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


class PersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


def _out(p: Person) -> PersonOut:
    return PersonOut(id=p.id, name=p.name, count=p.count)


@router.get("", response_model=PeopleOut)
def list_people(conn: Conn) -> PeopleOut:
    """The persons a row can be given, by name."""
    return PeopleOut(items=[_out(p) for p in service.people(conn)])


@router.post("", response_model=PersonOut, status_code=201)
def add_person(body: PersonIn, conn: Conn, response: Response) -> PersonOut:
    """Add a person. A name already there (any case) returns that person with 200, so a person is never
    added twice."""
    try:
        p, created = service.add(conn, body.name)
    except PersonError as e:
        raise HTTPException(status_code=400, detail={"code": e.code, "message": str(e)}) from None
    if not created:
        response.status_code = 200
    return _out(p)

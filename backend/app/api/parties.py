from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from app.api.deps import Conn
from app.repo.parties import PartyStat
from app.services import parties as service
from app.services.parties import PartyError

router = APIRouter(prefix="/api/parties", tags=["parties"])


class PartyOut(BaseModel):
    id: int
    kind: str  # self | person | merchant | institution
    name: str
    count: int  # rows given to this party
    debit_paise: int  # raw totals of those rows; nothing is left out here
    credit_paise: int
    aliases: int


class PartiesOut(BaseModel):
    items: list[PartyOut]


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    into: int  # the party that keeps the name, kind, aliases and rows


def _out(p: PartyStat) -> PartyOut:
    return PartyOut(id=p.id, kind=p.kind, name=p.name, count=p.count, debit_paise=p.debit_paise,
                    credit_paise=p.credit_paise, aliases=p.aliases)


def _refuse(e: PartyError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)})


@router.get("", response_model=PartiesOut)
def list_parties(conn: Conn, kind: Literal["self", "person", "merchant", "institution"] | None = None) -> PartiesOut:
    """Every party, or those of one kind, by name."""
    return PartiesOut(items=[_out(p) for p in service.listing(conn, kind)])


@router.patch("/{party_id}", response_model=PartyOut)
def rename_party(party_id: int, body: RenameIn, conn: Conn) -> PartyOut:
    try:
        return _out(service.rename(conn, party_id, body.name))
    except PartyError as e:
        raise _refuse(e) from None


@router.post("/{party_id}/merge", response_model=PartyOut)
def merge_party(party_id: int, body: MergeIn, conn: Conn) -> PartyOut:
    """Merge this party into `into`: its aliases, rows and recurring series move there and it is removed. This
    cannot be undone."""
    try:
        return _out(service.merge(conn, party_id, body.into))
    except PartyError as e:
        raise _refuse(e) from None

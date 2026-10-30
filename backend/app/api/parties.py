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


class MergedOut(PartyOut):
    merge_id: int  # for the Undo


class MovedOut(BaseModel):
    kind: str  # alias | payee_row | person_row | owner | series
    ref_id: int


class UnmergedOut(BaseModel):
    source_id: int
    restored: int
    kept: list[MovedOut]  # changed since the merge, so left with the target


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


@router.post("/{party_id}/merge", response_model=MergedOut)
def merge_party(party_id: int, body: MergeIn, conn: Conn) -> MergedOut:
    """Merge this party into `into`: its aliases, rows, UPI IDs and recurring series move there and it stops
    appearing in lists."""
    try:
        done = service.merge(conn, party_id, body.into)
    except PartyError as e:
        raise _refuse(e) from None
    return MergedOut(**_out(done.stat).model_dump(), merge_id=done.merge_id)


@router.post("/merges/{merge_id}/undo", response_model=UnmergedOut)
def undo_merge(merge_id: int, conn: Conn) -> UnmergedOut:
    """Show the merged party again and move back what is still where the merge put it. Anything changed since stays
    with the target and is listed in `kept`."""
    try:
        done = service.undo_merge(conn, merge_id)
    except PartyError as e:
        raise _refuse(e) from None
    return UnmergedOut(source_id=done.source_id, restored=done.restored,
                       kept=[MovedOut(kind=k.kind, ref_id=k.ref_id) for k in done.kept])

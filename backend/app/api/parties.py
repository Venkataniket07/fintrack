from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Conn
from app.repo.parties import PartyStat
from app.services import parties as service
from app.services.parties import PartyError
from app.services.people import Reason

router = APIRouter(prefix="/api/parties", tags=["parties"])


class LinkedPersonOut(BaseModel):
    person_id: int
    name: str
    rows: int  # rows of this payee given to the person


class PartyOut(BaseModel):
    id: int
    kind: str  # self | person | merchant | institution
    name: str
    count: int  # rows given to this party
    debit_paise: int  # raw totals of those rows; nothing is left out here
    credit_paise: int
    aliases: int
    linked: list[LinkedPersonOut] = []  # the people this payee's rows were given to, most rows first


class KeepApartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    other: int  # the payee it is not one business with


class KeptApartOut(BaseModel):
    id: int
    other: int


class MergedOut(PartyOut):
    merge_id: int  # for the Undo


class MovedOut(BaseModel):
    kind: str  # alias | payee_row | person_row | owner | series
    ref_id: int


class UnmergedOut(BaseModel):
    source_id: int
    restored: int
    kept: list[MovedOut]  # changed since the merge, so left with the target


class SharedSeriesOut(BaseModel):
    account_id: int
    account_name: str
    direction: str
    cadence: str
    amount_paise: int
    source_status: str
    target_status: str  # the target's series is the one that stays, with this status


class MergePreviewOut(BaseModel):
    series_before: int
    series_after: int
    shared: list[SharedSeriesOut]


class PartiesOut(BaseModel):
    items: list[PartyOut]


class ReasonOut(BaseModel):
    points: int
    text: str


class SameBusinessOut(BaseModel):
    business_key: str
    business_name: str
    source: PartyOut  # merged into the target if the user says yes
    target: PartyOut
    score: int  # 0 to 100: the points of the reasons added up
    reasons: list[ReasonOut]


class SameBusinessListOut(BaseModel):
    items: list[SameBusinessOut]


class SimilarNameOut(BaseModel):
    level: int  # 1 the same name after cleaning; 2 reordered, initials or a typo
    source: PartyOut  # merged into the target if the user says yes
    target: PartyOut
    score: int  # 0 to 100: the points of the reasons added up
    reasons: list[ReasonOut]


class SimilarNameListOut(BaseModel):
    items: list[SimilarNameOut]


class CheckedOut(BaseModel):
    last_checked: str | None  # when Find matches was last pressed, ISO 8601 UTC; null before the first time


class RenameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=1000)  # the service refuses past 100 with its own message; this only bounds the read


class MergeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    into: int  # the party that keeps the name, kind, aliases and rows
    accept_shared_series: bool = False  # say yes to two equal recurring payments becoming one


def _out(p: PartyStat) -> PartyOut:
    return PartyOut(id=p.id, kind=p.kind, name=p.name, count=p.count, debit_paise=p.debit_paise,
                    credit_paise=p.credit_paise, aliases=p.aliases,
                    linked=[LinkedPersonOut(**vars(x)) for x in p.linked])


def _reasons(reasons: list[Reason]) -> list[ReasonOut]:
    return [ReasonOut(points=r.points, text=r.text) for r in reasons]


def _refuse(e: PartyError) -> HTTPException:
    return HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)})


@router.get("", response_model=PartiesOut)
def list_parties(conn: Conn, kind: Literal["self", "person", "merchant", "institution"] | None = None,
                 q: Annotated[str | None, Query(max_length=200)] = None) -> PartiesOut:
    """Every party, or those of one kind, by name. `q` keeps those whose name, UPI IDs or row narrations contain every
    word of it, in any case."""
    return PartiesOut(items=[_out(p) for p in service.listing(conn, kind, q)])


@router.get("/same-business", response_model=SameBusinessListOut)
def same_business(conn: Conn) -> SameBusinessListOut:
    """Payees of one known business that were made apart, each with the payee it would merge into. Nothing is
    merged: say yes with the merge route."""
    return SameBusinessListOut(items=[
        SameBusinessOut(business_key=s.business_key, business_name=s.business_name, source=_out(s.source),
                        target=_out(s.target), score=s.score, reasons=_reasons(s.reasons))
        for s in service.same_business_suggestions(conn)])


@router.get("/similar-names", response_model=SimilarNameListOut)
def similar_names(conn: Conn) -> SimilarNameListOut:
    """Payees of one kind whose names fit, each pair with the payee it would merge into. A pair already offered as one
    business is left out. Nothing is merged: say yes with the merge route."""
    return SimilarNameListOut(items=[
        SimilarNameOut(level=s.level, source=_out(s.source), target=_out(s.target), score=s.score,
                       reasons=_reasons(s.reasons)) for s in service.similar_name_suggestions(conn)])


@router.get("/offers/checked", response_model=CheckedOut)
def offers_checked(conn: Conn) -> CheckedOut:
    return CheckedOut(last_checked=service.offers_last_checked(conn))


@router.post("/offers/checked", response_model=CheckedOut)
def mark_offers_checked(conn: Conn) -> CheckedOut:
    """Note that the user asked for matches just now; it changes no offer."""
    return CheckedOut(last_checked=service.mark_offers_checked(conn))


@router.patch("/{party_id}", response_model=PartyOut)
def rename_party(party_id: int, body: RenameIn, conn: Conn) -> PartyOut:
    try:
        return _out(service.rename(conn, party_id, body.name))
    except PartyError as e:
        raise _refuse(e) from None


@router.get("/{party_id}/merge-preview", response_model=MergePreviewOut)
def preview_merge(party_id: int, into: int, conn: Conn) -> MergePreviewOut:
    """How many recurring payments the two have now and would have once merged, and which ones they share."""
    try:
        p = service.merge_preview(conn, party_id, into)
    except PartyError as e:
        raise _refuse(e) from None
    return MergePreviewOut(series_before=p.series_before, series_after=p.series_after, shared=[
        SharedSeriesOut(account_id=x.account_id, account_name=x.account_name, direction=x.direction,
                        cadence=x.cadence, amount_paise=x.amount_paise, source_status=x.source_status,
                        target_status=x.target_status) for x in p.shared])


@router.post("/{party_id}/merge", response_model=MergedOut)
def merge_party(party_id: int, body: MergeIn, conn: Conn) -> MergedOut:
    """Merge this party into `into`: its aliases, rows, UPI IDs and recurring series move there and it stops
    appearing in lists. A recurring payment both have is refused (409 series_clash) until `accept_shared_series`."""
    try:
        done = service.merge(conn, party_id, body.into, body.accept_shared_series)
    except PartyError as e:
        raise _refuse(e) from None
    return MergedOut(**_out(done.stat).model_dump(), merge_id=done.merge_id)


@router.post("/{party_id}/keep-apart", response_model=KeptApartOut)
def keep_apart(party_id: int, body: KeepApartIn, conn: Conn) -> KeptApartOut:
    """"These two are not one business": the pair is not offered for a merge again. A merge by hand is still allowed."""
    try:
        service.keep_apart(conn, party_id, body.other)
    except PartyError as e:
        raise _refuse(e) from None
    return KeptApartOut(id=party_id, other=body.other)


@router.delete("/{party_id}/keep-apart/{other_id}", response_model=KeptApartOut)
def undo_keep_apart(party_id: int, other_id: int, conn: Conn) -> KeptApartOut:
    """Take the answer back, so the pair can be offered again."""
    try:
        service.undo_keep_apart(conn, party_id, other_id)
    except PartyError as e:
        raise _refuse(e) from None
    return KeptApartOut(id=party_id, other=other_id)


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

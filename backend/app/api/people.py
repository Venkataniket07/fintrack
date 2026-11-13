from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import MAX_IDS, MAX_OFFSET, Conn
from app.repo.parties import Person
from app.services import links as link_service
from app.services import people as service
from app.services.links import UntickedRows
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


class NameSuggestionOut(BaseModel):
    id: int
    payee_id: int | None
    payee_name: str | None
    txn_date: str  # ISO date
    direction: str  # debit | credit
    amount_paise: int
    narration: str
    matched: str  # name: the person's own name; linked_row: a name on a row already given to them


class NameSuggestionsOut(BaseModel):
    items: list[NameSuggestionOut]  # one page, newest first
    total: int


class ReasonOut(BaseModel):
    points: int
    text: str


class PersonFitOut(BaseModel):
    person_id: int
    name: str
    matched: str  # name: the person's own name; linked_row: a name on a row already given to them
    score: int  # 0 to 100: the points of the reasons added up
    reasons: list[ReasonOut]  # strongest first


class PersonFitsOut(BaseModel):
    items: list[PersonFitOut]


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    person_id: int
    txn_ids: list[int] = Field(min_length=1, max_length=MAX_IDS)  # the rows ticked
    link_future: bool | None = None  # answer to the unticked-rows warning: own the UPI IDs anyway (true) or not (false)


class LinkSavedOut(BaseModel):
    save_id: int | None  # null when nothing needed changing
    linked: int
    already: int
    skipped_hand_set: int
    owners_set: int


class LinkUndoneOut(BaseModel):
    restored: int
    kept: int  # rows changed since the save, left as they are
    owners_removed: int


class MineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    payee_id: int


class MineItemOut(BaseModel):
    payee_id: int
    payee_name: str
    save_id: int  # undo it with POST /api/people/links/{save_id}/undo
    saved_at: str


class MineListOut(BaseModel):
    items: list[MineItemOut]


class RecentOut(BaseModel):
    kind: str  # link | merge
    id: int  # undo a link with POST /api/people/links/{id}/undo, a merge with POST /api/parties/merges/{id}/undo
    at: str
    name: str  # the person the rows went to, or the payee the other was merged into
    source: str | None  # merge: the payee that was merged away
    payees: list[str]  # link: the payees whose rows were given, most rows first, three at most
    rows: int
    upi_ids: int  # link: UPI IDs now the person's
    names: int  # merge: names moved


class RecentListOut(BaseModel):
    items: list[RecentOut]  # newest first


class MarkedOut(BaseModel):
    save_id: int  # undo it like any save
    linked: int
    skipped_hand_set: int
    owners_set: int


class PersonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=1000)  # the service refuses past 100 with its own message; this only bounds the read


def _out(p: Person) -> PersonOut:
    return PersonOut(id=p.id, name=p.name, count=p.count)


@router.get("", response_model=PeopleOut)
def list_people(conn: Conn) -> PeopleOut:
    """The persons a row can be given, by name."""
    return PeopleOut(items=[_out(p) for p in service.people(conn)])


@router.get("/link-rows", response_model=LinkRowsOut)
def link_rows(payee: Annotated[list[int], Query(max_length=100)], conn: Conn) -> LinkRowsOut:
    """The rows of the chosen payees, newest first, to tick on the link screen. Changes nothing."""
    try:
        rows = service.rows_to_tick(conn, payee)
    except PersonError as e:
        raise _refuse(e) from None
    return LinkRowsOut(items=[
        LinkRowOut(id=t.row.id, payee_id=t.row.payee_id, payee_name=t.row.payee_name, txn_date=t.row.txn_date,
                   direction=t.row.direction, amount_paise=t.row.amount_paise, narration=t.row.narration,
                   person_id=t.row.person_id, person_name=t.row.person_name, hand_set=t.hand_set) for t in rows])


@router.get("/row-suggestions/{txn_id}", response_model=PersonFitsOut)
def row_suggestions(txn_id: int, conn: Conn) -> PersonFitsOut:
    """The people whose name this row carries, for its popup. Suggests only; a save is what links."""
    try:
        fits = service.person_suggestions_for_row(conn, txn_id)
    except PersonError as e:
        raise _refuse(e) from None
    return PersonFitsOut(items=[
        PersonFitOut(person_id=f.person_id, name=f.name, matched=f.matched, score=f.score,
                     reasons=[ReasonOut(points=r.points, text=r.text) for r in f.reasons]) for f in fits])


@router.get("/{person_id}/name-suggestions", response_model=NameSuggestionsOut)
def name_suggestions(person_id: int, conn: Conn, limit: Annotated[int, Query(ge=1, le=200)] = 50,
                     offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0) -> NameSuggestionsOut:
    """Rows nobody has been given whose cleaned name equals the person's name or a name on their rows. Changes nothing;
    a save is what links them."""
    try:
        got = service.name_suggestions(conn, person_id, limit, offset)
    except PersonError as e:
        raise _refuse(e) from None
    return NameSuggestionsOut(total=got.total, items=[
        NameSuggestionOut(id=s.row.id, payee_id=s.row.payee_id, payee_name=s.row.payee_name, txn_date=s.row.txn_date,
                          direction=s.row.direction, amount_paise=s.row.amount_paise, narration=s.row.narration,
                          matched=s.matched) for s in got.items])


def _refuse(e: PersonError) -> HTTPException:
    detail: dict[str, object] = {"code": e.code, "message": str(e)}
    if isinstance(e, UntickedRows):
        detail["count"] = e.count
    return HTTPException(status_code=e.status, detail=detail)


@router.post("/links", response_model=LinkSavedOut)
def save_link(body: LinkIn, conn: Conn) -> LinkSavedOut:
    """Give the ticked rows to a person and own the UPI IDs on them. Rows whose person the user chose are skipped. If
    rows with such a UPI ID are left unticked this answers 409 `unticked_rows` with their count, and nothing is
    written until the request is sent again with `link_future` true or false."""
    try:
        s = link_service.save(conn, body.person_id, body.txn_ids, body.link_future)
    except PersonError as e:
        raise _refuse(e) from None
    return LinkSavedOut(save_id=s.save_id, linked=s.linked, already=s.already, skipped_hand_set=s.skipped_hand_set,
                        owners_set=s.owners_set)


@router.get("/mine", response_model=MineListOut)
def list_mine(conn: Conn) -> MineListOut:
    """The payees marked as yours and not taken back, newest first, each with the save that undoes it."""
    return MineListOut(items=[MineItemOut(payee_id=m.payee_id, payee_name=m.payee_name, save_id=m.save_id,
                                          saved_at=m.saved_at) for m in link_service.marked_mine(conn)])


@router.get("/recent", response_model=RecentListOut)
def recent(conn: Conn) -> RecentListOut:
    """The links and merges that can still be undone, newest first. A payee marked as yours is in `/mine`."""
    return RecentListOut(items=[
        RecentOut(kind=r.kind, id=r.id, at=r.at, name=r.name, source=r.source, payees=list(r.payees), rows=r.rows,
                  upi_ids=r.upi_ids, names=r.names) for r in link_service.recent(conn)])


@router.post("/mine", response_model=MarkedOut)
def mark_mine(body: MineIn, conn: Conn) -> MarkedOut:
    """Mark a payee as yours: its UPI IDs become yours, its rows show "You" and it leaves the payee list. Totals and
    series are untouched. Undo it with `/links/{save_id}/undo`."""
    try:
        m = link_service.mark_mine(conn, body.payee_id)
    except PersonError as e:
        raise _refuse(e) from None
    return MarkedOut(save_id=m.save_id, linked=m.linked, skipped_hand_set=m.skipped_hand_set, owners_set=m.owners_set)


@router.post("/links/{save_id}/undo", response_model=LinkUndoneOut)
def undo_link(save_id: int, conn: Conn) -> LinkUndoneOut:
    """Take back exactly what one save set."""
    try:
        u = link_service.undo(conn, save_id)
    except PersonError as e:
        raise _refuse(e) from None
    return LinkUndoneOut(restored=u.restored, kept=u.kept, owners_removed=u.owners_removed)


@router.post("", response_model=PersonOut, status_code=201)
def add_person(body: PersonIn, conn: Conn, response: Response) -> PersonOut:
    """Add a person. A name already there (any case) returns that person with 200, so a person is never
    added twice."""
    try:
        p, created = service.add(conn, body.name)
    except PersonError as e:
        raise _refuse(e) from None
    if not created:
        response.status_code = 200
    return _out(p)

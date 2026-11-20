from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import MAX_OFFSET, Conn
from app.api.transactions import TransactionOut, row_out
from app.repo.db import Connection
from app.services import transfers as service
from app.services.people import PersonError
from app.services.transfers import LinkView, Side, TransferError

router = APIRouter(prefix="/api/transfers", tags=["transfers"])

_STATUS = {"transfer_not_found": 404, "transaction_not_found": 404, "account_not_found": 404, "not_suggested": 409,
           "not_confirmed": 409, "not_rejected": 409, "already_linked": 409, "invalid_link": 400, "same_account": 400,
           "wrong_direction": 400, "amount_mismatch": 400, "not_a_near_miss": 404, "already_answered": 409,
           "invalid_answer": 400, "not_offered": 404, "not_answered": 404, "not_a_no": 409}
MAX_PAGE = 500


class ReasonOut(BaseModel):
    code: str  # amount | date | own_name | own_vpa | own_account | channel | rivals | sweep | cash | manual | one_sided
    text: str  # plain words; names no party, number or amount
    points: int  # what it added to (or took from) the score


class SideOut(BaseModel):
    account_id: int
    account_name: str
    bank: str | None  # the account's bank profile; null for cash
    last4: str | None  # the last four digits of its masked number
    transaction: TransactionOut | None  # null: an account with no statement row for this leg


class LinkOut(BaseModel):
    id: int
    status: str  # suggested | confirmed | rejected
    source: str  # matcher | manual
    score: int | None  # 0..100; null for a link made by hand
    amount_paise: int
    debit: SideOut
    credit: SideOut
    reasons: list[ReasonOut]
    created_at: str
    decided_at: str | None


class LinkPageOut(BaseModel):
    items: list[LinkOut]
    total: int  # links with the status asked for
    counts: dict[str, int]  # suggested, confirmed, rejected
    limit: int
    offset: int
    last_checked: str | None  # when transfers were last searched for; null before the first search


class MatchOut(BaseModel):
    suggested: int  # two-sided pairs added
    sweeps: int  # SBI sweeps added
    cash: int  # ATM withdrawals and cash deposits linked to the cash account


class UnlinkOut(BaseModel):
    link: LinkOut | None  # the suggestion it went back to; null when a link made by hand was removed


class ManualIn(BaseModel):
    """Link `transaction_id` to the opposite row `other_transaction_id`, or to `account_id` (an own account with
    no statement). Exactly one of the two."""
    model_config = ConfigDict(extra="forbid")
    transaction_id: int
    other_transaction_id: int | None = None
    account_id: int | None = None


class MissedPairOut(BaseModel):
    debit: SideOut
    credit: SideOut
    days_apart: int
    score: int  # 0..100 from the amount, the days apart and the channel; there is no evidence, so it stays low


class MissedPageOut(BaseModel):
    items: list[MissedPairOut]
    answered: int  # pairs the user has answered, yes or no
    size: int  # answered plus open pairs never pass this


class AnswerIn(BaseModel):
    """"Skip" is not sent: a skipped pair stays as it was."""
    model_config = ConfigDict(extra="forbid")
    debit_transaction_id: int
    credit_transaction_id: int
    answer: Literal["yes", "no"]


class AnswerOut(BaseModel):
    link: LinkOut | None  # the link a "yes" made; null for "no"
    answered: int


class OwnPayeeOut(BaseModel):
    payee_id: int
    payee_name: str
    transfers: int  # confirmed transfers with a row that names one of its UPI IDs
    last_date: str


class OwnPayeeListOut(BaseModel):
    items: list[OwnPayeeOut]


class OwnPayeeAnswerIn(BaseModel):
    """"Skip" is not sent: a payee not answered is asked again."""
    model_config = ConfigDict(extra="forbid")
    payee_id: int
    answer: Literal["yes", "no"]


class MissUndoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    debit_transaction_id: int
    credit_transaction_id: int


class MissUndoOut(BaseModel):
    answered: int


class OwnPayeeAnswerOut(BaseModel):
    save_id: int | None  # a yes: undo it with POST /api/people/links/{save_id}/undo; a no: null
    alias_ids: list[int]  # a no: the UPI IDs it was kept for, which POST /own-payees/answer/undo takes back; a yes: empty


class OwnPayeeUndoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    alias_ids: list[int] = Field(max_length=500)


class OwnPayeeUndoOut(BaseModel):
    restored: int


Marks = dict[int, tuple[int, str]]  # row id -> (link id, status) for rows in a suggested or confirmed link


def _marks(conn: Connection, views: list[LinkView]) -> Marks:
    ids = [t.id for v in views for t in (v.debit.txn, v.credit.txn) if t is not None]
    return service.live_links(conn, ids)


def _side(s: Side, marks: Marks) -> SideOut:
    t = s.txn
    return SideOut(account_id=s.account_id, account_name=s.account_name, bank=s.bank, last4=s.last4,
                   transaction=None if t is None else row_out(t, marks.get(t.id)))


def _out(v: LinkView, marks: Marks) -> LinkOut:
    k = v.link
    return LinkOut(
        id=k.id, status=k.status, source=k.source, score=k.score, amount_paise=k.amount_paise,
        debit=_side(v.debit, marks), credit=_side(v.credit, marks),
        reasons=[ReasonOut(code=r.code, text=r.text, points=r.points) for r in v.reasons],
        created_at=k.created_at, decided_at=k.decided_at)


def _one(conn: Connection, v: LinkView) -> LinkOut:
    return _out(v, _marks(conn, [v]))


def _http(e: TransferError) -> HTTPException:
    return HTTPException(status_code=_STATUS[e.code], detail={"code": e.code, "message": str(e)})


@router.get("", response_model=LinkPageOut)
def list_links(
    conn: Conn,
    status: Literal["suggested", "confirmed", "rejected"] = "suggested",
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> LinkPageOut:
    """Links with one status, newest first, each with the reasons that explain it. `counts` covers all statuses."""
    page = service.list_links(conn, status, limit, offset)
    marks = _marks(conn, page.items)
    return LinkPageOut(items=[_out(v, marks) for v in page.items], total=page.total, counts=page.counts,
                       limit=page.limit, offset=page.offset, last_checked=page.last_checked)


@router.get("/possible-misses", response_model=MissedPageOut)
def possible_misses(conn: Conn) -> MissedPageOut:
    """Pairs that fit every matching rule but show no sign of being the user's own money, in a fixed order, to
    ask about. A row is in one pair at most."""
    page = service.missed_page(conn)
    ids = [t.id for p in page.items for t in (p.debit.txn, p.credit.txn) if t is not None]
    marks = service.live_links(conn, ids)
    return MissedPageOut(
        items=[MissedPairOut(debit=_side(p.debit, marks), credit=_side(p.credit, marks), days_apart=p.days_apart,
                           score=p.score)
               for p in page.items], answered=page.answered, size=page.size)


@router.post("/possible-misses/answer", response_model=AnswerOut)
def answer_miss(body: AnswerIn, conn: Conn) -> AnswerOut:
    """"yes" links the pair by hand and confirms it (unlink it to take it back); "no" hides the pair until its
    answer is taken back with POST /possible-misses/answer/undo."""
    try:
        view = service.answer_missed(conn, body.debit_transaction_id, body.credit_transaction_id, body.answer)
    except TransferError as e:
        raise _http(e) from None
    return AnswerOut(link=None if view is None else _one(conn, view), answered=service.answered_count(conn))


@router.post("/possible-misses/answer/undo", response_model=MissUndoOut)
def undo_miss(body: MissUndoIn, conn: Conn) -> MissUndoOut:
    """Take back a "no": the pair is asked about again. A "yes" is undone by unlinking it."""
    try:
        service.undo_missed_no(conn, body.debit_transaction_id, body.credit_transaction_id)
    except TransferError as e:
        raise _http(e) from None
    return MissUndoOut(answered=service.answered_count(conn))


@router.get("/own-payees", response_model=OwnPayeeListOut)
def own_payees(conn: Conn) -> OwnPayeeListOut:
    """Payees on confirmed transfers that the user has not said anything about, to ask "is this you?"."""
    return OwnPayeeListOut(items=[OwnPayeeOut(**vars(o)) for o in service.own_payee_offers(conn)])


@router.post("/own-payees/answer", response_model=OwnPayeeAnswerOut)
def answer_own_payee(body: OwnPayeeAnswerIn, conn: Conn) -> OwnPayeeAnswerOut:
    """"yes" marks the payee as yours (undo it like any save); "no" is kept, with the UPI IDs it covers, and the payee
    is not offered again unless those are sent to POST /own-payees/answer/undo."""
    try:
        done = service.answer_own_payee(conn, body.payee_id, body.answer)
        return OwnPayeeAnswerOut(save_id=done.save_id, alias_ids=done.alias_ids)
    except TransferError as e:
        raise _http(e) from None
    except PersonError as e:
        raise HTTPException(status_code=e.status, detail={"code": e.code, "message": str(e)}) from None


@router.post("/own-payees/answer/undo", response_model=OwnPayeeUndoOut)
def undo_own_payee_no(body: OwnPayeeUndoIn, conn: Conn) -> OwnPayeeUndoOut:
    """Take back a payee's "no" by the UPI IDs the answer named: the payee is offered again."""
    return OwnPayeeUndoOut(restored=service.undo_own_payee_no(conn, body.alias_ids))


@router.post("/match", response_model=MatchOut)
def match(conn: Conn) -> MatchOut:
    """Look for new suggestions among rows that are in no link. Nothing is confirmed."""
    r = service.run_matcher(conn)
    return MatchOut(suggested=r.suggested, sweeps=r.sweeps, cash=r.cash)


@router.post("", response_model=LinkOut, status_code=201)
def link_manually(body: ManualIn, conn: Conn) -> LinkOut:
    """A link the user makes by hand. It is confirmed at once."""
    try:
        return _one(conn, service.link_manually(conn, body.transaction_id, body.other_transaction_id, body.account_id))
    except TransferError as e:
        raise _http(e) from None


@router.post("/{link_id}/confirm", response_model=LinkOut)
def confirm(link_id: int, conn: Conn) -> LinkOut:
    try:
        return _one(conn, service.confirm(conn, link_id))
    except TransferError as e:
        raise _http(e) from None


@router.post("/{link_id}/reject", response_model=LinkOut)
def reject(link_id: int, conn: Conn) -> LinkOut:
    """Remembered: the matcher does not suggest this pair again."""
    try:
        return _one(conn, service.reject(conn, link_id))
    except TransferError as e:
        raise _http(e) from None


@router.post("/{link_id}/unlink", response_model=UnlinkOut)
def unlink(link_id: int, conn: Conn) -> UnlinkOut:
    """Undo a confirmation: a matcher link becomes a suggestion again; one made by hand is removed."""
    try:
        v = service.unlink(conn, link_id)
    except TransferError as e:
        raise _http(e) from None
    return UnlinkOut(link=None if v is None else _one(conn, v))


@router.post("/{link_id}/restore", response_model=LinkOut)
def restore(link_id: int, conn: Conn) -> LinkOut:
    """Undo a rejection: the link is a suggestion again."""
    try:
        return _one(conn, service.restore(conn, link_id))
    except TransferError as e:
        raise _http(e) from None

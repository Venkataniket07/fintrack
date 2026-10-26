from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Conn
from app.repo.db import Connection
from app.repo.transactions import Transaction, TxnFilter
from app.services import transactions as service
from app.services.transactions import TransactionError

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

_STATUS = {"transaction_not_found": 404, "unknown_category": 400, "bad_range": 400, "conflicting_filters": 400,
           "rows_changed": 409}
MAX_PAGE = 500


class TransactionOut(BaseModel):
    id: int
    account_id: int
    txn_date: str  # ISO date
    direction: str  # debit | credit
    amount_paise: int  # positive; the direction says which side
    balance_paise: int | None  # the bank's running balance, as printed
    narration: str
    ref_no: str | None
    channel: str | None
    flags: list[str]  # balance-break | long-narration | header-text
    category_key: str | None
    category_source: str  # none | rule | manual
    transfer_link_id: int | None = None  # the suggested or confirmed transfer this row is in
    transfer_status: str | None = None  # suggested | confirmed; a rejected link does not hold the row


class PageOut(BaseModel):
    items: list[TransactionOut]
    total: int  # rows matching the filters, not only this page
    limit: int
    offset: int


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_key: str


class SimilarOut(BaseModel):
    basis: str | None  # vpa | name; null when the row names no counterparty
    match: str | None  # the VPA or cleaned name the rows share
    count: int
    items: list[TransactionOut]


class CandidatesOut(BaseModel):
    count: int  # rows that could pair, in all; `items` holds the nearest in date
    items: list[TransactionOut]


class ApplyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_key: str
    transaction_ids: Annotated[list[int], Field(min_length=1)]  # the rows the user confirmed


class AppliedOut(BaseModel):
    changed: int


def row_out(t: Transaction, transfer: tuple[int, str] | None = None) -> TransactionOut:
    """`transfer` is (link id, status) when the row is in a suggested or confirmed transfer."""
    return TransactionOut(
        id=t.id, account_id=t.account_id, txn_date=t.txn_date, direction=t.direction, amount_paise=t.amount_paise,
        balance_paise=t.balance_paise, narration=t.narration, ref_no=t.ref_no, channel=t.channel,
        flags=list(t.flags), category_key=t.category_key, category_source=t.category_source,
        transfer_link_id=None if transfer is None else transfer[0],
        transfer_status=None if transfer is None else transfer[1])


def _outs(conn: Connection, rows: list[Transaction]) -> list[TransactionOut]:
    marks = service.transfer_marks(conn, [t.id for t in rows])
    return [row_out(t, marks.get(t.id)) for t in rows]


def _http(e: TransactionError) -> HTTPException:
    return HTTPException(status_code=_STATUS[e.code], detail={"code": e.code, "message": str(e)})


@router.get("", response_model=PageOut)
def list_transactions(
    conn: Conn,
    account_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    uncategorised: bool | None = None,
    flagged: bool | None = None,
    transfer: Literal["none", "suggested", "confirmed", "any"] | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PageOut:
    """Rows newest first. `uncategorised` and `flagged` filter both ways: true for those rows only, false for
    the rest, left out for all. `transfer` keeps the rows in no transfer (none), in a suggested or a confirmed
    one, or in either (any); a rejected link holds no row."""
    f = TxnFilter(account_id, None if date_from is None else date_from.isoformat(),
                  None if date_to is None else date_to.isoformat(), category, uncategorised, flagged, transfer)
    try:
        page = service.list_page(conn, f, limit, offset)
    except TransactionError as e:
        raise _http(e) from None
    return PageOut(items=_outs(conn, page.items), total=page.total, limit=page.limit, offset=page.offset)


@router.patch("/{txn_id}", response_model=TransactionOut)
def set_category(txn_id: int, body: CategoryIn, conn: Conn) -> TransactionOut:
    """Categorise one row by hand. A rules reload never replaces it."""
    try:
        return _outs(conn, [service.set_category(conn, txn_id, body.category_key)])[0]
    except TransactionError as e:
        raise _http(e) from None


@router.get("/{txn_id}/similar", response_model=SimilarOut)
def get_similar(txn_id: int, conn: Conn) -> SimilarOut:
    """Rows with the same VPA (else the same cleaned name) in any account, not categorised by hand."""
    try:
        s = service.similar(conn, txn_id)
    except TransactionError as e:
        raise _http(e) from None
    return SimilarOut(basis=s.basis, match=s.match, count=s.count, items=_outs(conn, s.items))


@router.get("/{txn_id}/link-candidates", response_model=CandidatesOut)
def get_link_candidates(txn_id: int, conn: Conn) -> CandidatesOut:
    """Rows a link by hand could pair this row with: the opposite direction, the same amount, another account,
    in no live transfer. Nearest date first. Reading this links nothing."""
    try:
        c = service.link_candidates(conn, txn_id)
    except TransactionError as e:
        raise _http(e) from None
    return CandidatesOut(count=c.count, items=_outs(conn, c.items))


@router.post("/{txn_id}/similar/apply", response_model=AppliedOut)
def apply_similar(txn_id: int, body: ApplyIn, conn: Conn) -> AppliedOut:
    """Categorise the confirmed similar rows by hand. All or nothing: a row that is no longer similar (or
    was categorised by hand meanwhile) refuses the whole request."""
    try:
        return AppliedOut(changed=service.apply_similar(conn, txn_id, body.category_key, body.transaction_ids))
    except TransactionError as e:
        raise _http(e) from None

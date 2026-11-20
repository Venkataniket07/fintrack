from collections.abc import Mapping
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.deps import MAX_IDS, MAX_OFFSET, Conn
from app.repo.db import Connection
from app.repo.transactions import Transaction, TxnFilter
from app.services import transactions as service
from app.services.people import PersonError, rows_with_person_suggestion
from app.services.transactions import Edit, TransactionError

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

_STATUS = {"transaction_not_found": 404, "unknown_category": 400, "bad_range": 400, "conflicting_filters": 400,
           "rows_changed": 409, "note_too_long": 400, "unknown_person": 400, "bad_name": 400}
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
    transfer_score: int | None = None  # how strong that link's match is, 0 to 100; null when the row is in none
    person_suggested: bool = False  # the row has no person and its popup would suggest one (suggests only)
    note: str | None = None  # the user's own text
    payee_id: int | None = None  # who the narration names, found by the app
    payee_name: str | None = None
    person_id: int | None = None  # who the money went to or came from, when the user said so
    person_name: str | None = None
    person_source: str | None = None  # manual: chosen by the user (no person: chose nobody) | link: by a saved link
    description: str = ""  # a short line for lists: the person, the counterparty, or the cleaned narration


class PageOut(BaseModel):
    items: list[TransactionOut]
    total: int  # rows matching the filters, not only this page
    amount_paise: int  # the amounts of every matching row added up (debits and credits alike), not only this page's
    limit: int
    offset: int


class EditIn(BaseModel):
    """Only the fields sent are changed; null clears a note or a person."""
    model_config = ConfigDict(extra="forbid")
    category_key: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=5000)  # the service refuses past 500 with its own message
    person_id: int | None = None

    @model_validator(mode="after")
    def _something(self) -> "EditIn":
        if not self.model_fields_set:
            raise ValueError("send category_key, note or person_id")
        if "category_key" in self.model_fields_set and self.category_key is None:
            raise ValueError("category_key cannot be cleared")
        return self


class SimilarOut(BaseModel):
    basis: str | None  # vpa | name; null when the row names no counterparty
    match: str | None  # the VPA or cleaned name the rows share
    count: int
    items: list[TransactionOut]


class CandidatesOut(BaseModel):
    count: int  # rows that could pair, in all; `items` holds the nearest in date
    items: list[TransactionOut]


class ApplyIn(BaseModel):
    """A category or a person, not both, for the rows the user confirmed. `hand_set_ids` are rows whose category (or
    person) the user chose by hand earlier and now changes on purpose; they are named apart so that an
    ordinary list never touches one."""
    model_config = ConfigDict(extra="forbid")
    category_key: str | None = Field(default=None, max_length=100)
    person_id: int | None = None
    transaction_ids: list[int] = Field(default_factory=list, max_length=MAX_IDS)
    hand_set_ids: list[int] = Field(default_factory=list, max_length=MAX_IDS)

    @model_validator(mode="after")
    def _one(self) -> "ApplyIn":
        if (self.category_key is None) == (self.person_id is None):
            raise ValueError("send category_key or person_id, not both")
        if not self.transaction_ids and not self.hand_set_ids:
            raise ValueError("send at least one row")
        return self


class Earlier(BaseModel):
    """What a row held before a bulk apply: its category key (or person id) and where that came from."""
    model_config = ConfigDict(extra="forbid")
    id: int
    value: str | int | None
    source: str | None


class AppliedOut(BaseModel):
    changed: int
    previous: list[Earlier] = []  # what each changed row held, for `POST /similar/undo`


class UndoIn(BaseModel):
    """What was applied (a category or a person) and what the rows held before, as the apply answered."""
    model_config = ConfigDict(extra="forbid")
    category_key: str | None = Field(default=None, max_length=100)
    person_id: int | None = None
    rows: Annotated[list[Earlier], Field(min_length=1, max_length=MAX_IDS)]

    @model_validator(mode="after")
    def _fits(self) -> "UndoIn":
        if (self.category_key is None) == (self.person_id is None):
            raise ValueError("send category_key or person_id, not both")
        for r in self.rows:
            if self.category_key is not None:
                # the table holds a key exactly when the source is not 'none'
                ok = (r.value is None or isinstance(r.value, str)) and r.source in ("none", "rule", "manual") \
                    and (r.source == "none") == (r.value is None)
            else:
                ok = (r.value is None or isinstance(r.value, int)) and r.source in (None, "manual", "link") \
                    and (r.value is None or r.source is not None)
            if not ok:
                raise ValueError("a row's earlier value does not fit the table")
        return self


class RestoredOut(BaseModel):
    restored: int


def row_out(t: Transaction, transfer: tuple[int, str] | None = None, names: Mapping[int, str] | None = None,
            me: int | None = None, score: int | None = None, suggested: bool = False) -> TransactionOut:
    """`transfer` is (link id, status) when the row is in a suggested or confirmed transfer; `names` maps party ids
    to names, for the row's payee and person (left out, the row names neither). A row whose person is `me`, the user's
    own party, reads "You": that is how a payee marked as yours shows. `score` is the transfer link's match score and
    `suggested` says a person is suggested for the row."""
    names = names or {}
    payee = None if t.party_id is None else names.get(t.party_id)
    person = None if t.person_id is None else "You" if t.person_id == me else names.get(t.person_id)
    return TransactionOut(
        id=t.id, account_id=t.account_id, txn_date=t.txn_date, direction=t.direction, amount_paise=t.amount_paise,
        balance_paise=t.balance_paise, narration=t.narration, ref_no=t.ref_no, channel=t.channel,
        flags=list(t.flags), category_key=t.category_key, category_source=t.category_source,
        transfer_link_id=None if transfer is None else transfer[0],
        transfer_status=None if transfer is None else transfer[1], transfer_score=score,
        person_suggested=suggested, note=t.note,
        payee_id=None if payee is None else t.party_id, payee_name=payee,
        person_id=None if person is None else t.person_id, person_name=person, person_source=t.person_source,
        description=service.description(t, person))


def _outs(conn: Connection, rows: list[Transaction]) -> list[TransactionOut]:
    marks = service.transfer_marks(conn, [t.id for t in rows])
    names = service.party_names(conn, rows)
    me = service.self_party_id(conn)
    scores = service.transfer_scores(conn, [m[0] for m in marks.values()])
    suggested = rows_with_person_suggestion(conn, rows)
    return [row_out(t, marks.get(t.id), names, me, None if t.id not in marks else scores.get(marks[t.id][0]),
                    t.id in suggested)
            for t in rows]


def _http(e: TransactionError | PersonError) -> HTTPException:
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
    transfer: Literal["none", "suggested", "confirmed", "any", "not_confirmed"] | None = None,
    direction: Literal["debit", "credit"] | None = None,
    kind: Literal["spend", "income", "invest", "transfer", "review"] | None = None,
    party_id: int | None = None,
    involving_id: int | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> PageOut:
    """Rows newest first. `uncategorised` and `flagged` filter both ways: true for those rows only, false for
    the rest, left out for all. `transfer` keeps the rows in no transfer (none), in a suggested or a confirmed
    one, or in either (any), or in no confirmed one (not_confirmed: what the report totals count); a rejected
    link holds no row. `direction` keeps one side. `kind` keeps the rows the period summary counts as spend or
    income, investment rows, the rows it leaves out (transfer), or the rows that still need a decision (review:
    no category, a flag, or a suggested transfer, and no confirmed one). `party_id` keeps the rows of one payee and
    `involving_id` the rows that name one party as payee or as person, the rows its count adds up. `q` keeps the rows
    where every word typed is in the payee, the person, the note or the narration, in any case.
    Together they list the rows behind one report line."""
    f = TxnFilter(account_id, None if date_from is None else date_from.isoformat(),
                  None if date_to is None else date_to.isoformat(), category, uncategorised, flagged, transfer,
                  direction, kind, party_id, q, involving_id=involving_id)
    try:
        page = service.list_page(conn, f, limit, offset)
    except TransactionError as e:
        raise _http(e) from None
    return PageOut(items=_outs(conn, page.items), total=page.total, amount_paise=page.amount_paise, limit=page.limit,
                   offset=page.offset)


@router.patch("/{txn_id}", response_model=TransactionOut)
def edit(txn_id: int, body: EditIn, conn: Conn) -> TransactionOut:
    """Change one row's category, note or person, all or nothing. A category or a person set here is the user's
    own, and a rules reload never replaces either."""
    sent = body.model_fields_set
    e = Edit(category_key=body.category_key, set_note="note" in sent, note=body.note,
             set_person="person_id" in sent, person_id=body.person_id)
    try:
        return _outs(conn, [service.edit(conn, txn_id, e)])[0]
    except (TransactionError, PersonError) as err:
        raise _http(err) from None


@router.post("/{txn_id}/category/automatic", response_model=TransactionOut)
def automatic_category(txn_id: int, conn: Conn) -> TransactionOut:
    """Give a row whose category the user chose back to the rules: it gets what they say now. A row that was not
    chosen by hand is returned unchanged."""
    try:
        return _outs(conn, [service.automatic_category(conn, txn_id)])[0]
    except TransactionError as err:
        raise _http(err) from None


@router.get("/{txn_id}/similar", response_model=SimilarOut)
def get_similar(txn_id: int, conn: Conn,
                for_: Annotated[Literal["category", "person"], Query(alias="for")] = "category",
                include_manual: bool = False) -> SimilarOut:
    """Rows with the same VPA (else the same cleaned name) in any account, whose category (or, for a person,
    whose person) was not set by hand; with `include_manual` the rows the user set by hand too, each saying so
    in `category_source` (or `person_source`)."""
    try:
        s = service.similar(conn, txn_id, for_, include_manual)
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
    """Give the confirmed similar rows a category, or a person, by hand. All or nothing: a row that is no longer
    similar (or was set by hand meanwhile, unless named in `hand_set_ids`) refuses the whole request. The answer
    says what each changed row held before, which `POST /similar/undo` takes back."""
    try:
        if body.person_id is not None:
            done = service.apply_similar_person(conn, txn_id, body.person_id, body.transaction_ids, body.hand_set_ids)
        else:
            assert body.category_key is not None  # the model allows one of the two
            done = service.apply_similar(conn, txn_id, body.category_key, body.transaction_ids, body.hand_set_ids)
    except (TransactionError, PersonError) as e:
        raise _http(e) from None
    return AppliedOut(changed=done.changed, previous=[Earlier(id=r.id, value=r.value, source=r.source)
                                                     for r in done.previous])


@router.post("/similar/undo", response_model=RestoredOut)
def undo_similar(body: UndoIn, conn: Conn) -> RestoredOut:
    """Take back a bulk apply: each row goes back to what it held, but only while it still holds what was applied,
    by hand. A row changed since is left as it is, so `restored` can be less than the rows sent."""
    rows = [service.Earlier(r.id, r.value, r.source) for r in body.rows]
    if body.person_id is not None:
        return RestoredOut(restored=service.undo_apply_person(conn, body.person_id, rows))
    assert body.category_key is not None  # the model allows one of the two
    return RestoredOut(restored=service.undo_apply_category(conn, body.category_key, rows))

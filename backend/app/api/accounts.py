from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, StringConstraints

from app.api.deps import Conn
from app.services import accounts as service
from app.services.accounts import AccountNotFound, AccountView, InvalidAccount, OwnNameConflict

router = APIRouter(prefix="/api/accounts", tags=["accounts"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Bank = Annotated[str, StringConstraints(max_length=100)]
AccountNo = Annotated[str, StringConstraints(max_length=40)]


class SnapshotOut(BaseModel):
    snapshot_date: str  # ISO date the balance was observed
    balance_paise: int
    source: str  # statement_header | statement_footer | manual


class StatementsOut(BaseModel):
    period_from: str  # the first date any active statement covers
    period_to: str  # the last
    balance_check: str  # pass | fail | accepted | not_run, over all of them
    behind: bool  # the last statement ends over 14 days before the newest of any account


class AccountOut(BaseModel):
    id: int
    kind: str
    bank: str | None
    name: str
    account_no_masked: str | None
    parent_account_id: int | None
    snapshot: SnapshotOut | None  # latest observed balance, shown "as of" its date
    holder_name: str | None  # the name a statement printed, offered as the user's own name
    holder_name_status: str | None  # None | suggested | confirmed | rejected
    statements: StatementsOut | None  # null: no active statement with dates (cash, or nothing imported)


class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")  # the owner is always the user
    kind: Literal["savings", "current", "deposit", "cash", "credit_card"]
    name: Name
    bank: Bank | None = None
    account_no_masked: AccountNo | None = None
    parent_account_id: int | None = None


class AccountPatch(BaseModel):
    """Only the fields sent change. Kind and bank are fixed once the account exists."""
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    account_no_masked: AccountNo | None = None
    parent_account_id: int | None = None


def _out(view: AccountView) -> AccountOut:
    a, s, st = view.account, view.snapshot, view.statements
    return AccountOut(
        id=a.id, kind=a.kind, bank=a.bank, name=a.name, account_no_masked=a.account_no_masked,
        parent_account_id=a.parent_account_id, holder_name=a.holder_name, holder_name_status=a.holder_name_status,
        snapshot=None if s is None else SnapshotOut(
            snapshot_date=s.snapshot_date, balance_paise=s.balance_paise, source=s.source),
        statements=None if st is None else StatementsOut(
            period_from=st.period_from, period_to=st.period_to, balance_check=st.balance_check, behind=st.behind))


def _http(e: Exception) -> HTTPException:
    if isinstance(e, AccountNotFound):
        return HTTPException(status_code=404, detail=str(e))
    return HTTPException(status_code=409 if isinstance(e, OwnNameConflict) else 400, detail=str(e))


@router.get("", response_model=list[AccountOut])
def list_accounts(conn: Conn) -> list[AccountOut]:
    return [_out(v) for v in service.list_accounts(conn)]


@router.post("", response_model=AccountOut, status_code=201)
def create_account(body: AccountIn, conn: Conn) -> AccountOut:
    try:
        return _out(service.create_account(conn, body.kind, body.name, body.bank, body.account_no_masked,
                                           body.parent_account_id))
    except InvalidAccount as e:
        raise _http(e) from e


@router.patch("/{account_id}", response_model=AccountOut)
def update_account(account_id: int, body: AccountPatch, conn: Conn) -> AccountOut:
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name", "") is None:
        raise HTTPException(status_code=400, detail="name must not be blank")
    try:
        return _out(service.update_account(conn, account_id, changes))
    except (AccountNotFound, InvalidAccount) as e:
        raise _http(e) from e


@router.post("/{account_id}/own-name/confirm", response_model=AccountOut)
def confirm_own_name(account_id: int, conn: Conn) -> AccountOut:
    """The user accepts the suggested holder name: it becomes a name alias of their own."""
    try:
        return _out(service.confirm_own_name(conn, account_id))
    except (AccountNotFound, OwnNameConflict) as e:
        raise _http(e) from e


@router.post("/{account_id}/own-name/reject", response_model=AccountOut)
def reject_own_name(account_id: int, conn: Conn) -> AccountOut:
    try:
        return _out(service.reject_own_name(conn, account_id))
    except (AccountNotFound, OwnNameConflict) as e:
        raise _http(e) from e

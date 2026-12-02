from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import Conn
from app.services import reports
from app.services.reports import Group, ReportError

router = APIRouter(prefix="/api/reports", tags=["reports"])


class LineOut(BaseModel):
    key: str | None  # category key; null for the uncategorised line
    label: str
    count: int
    amount_paise: int
    pending_count: int  # of these rows, the legs of a suggested transfer that waits (counted in the line)
    pending_paise: int


class PayeeLineOut(BaseModel):
    party_id: int | None  # null: rows with no payee
    name: str | None
    count: int
    amount_paise: int


class GroupOut(BaseModel):
    total_paise: int
    count: int
    lines: list[LineOut]  # largest first, uncategorised last


class InvestedOut(GroupOut):
    payees: list[PayeeLineOut]  # the same rows by payee, largest first, those with none last


class InvestmentOut(BaseModel):
    invested: InvestedOut  # money put in (debits)
    redeemed: GroupOut  # money taken out (credits); never income


class ExcludedLineOut(BaseModel):
    reason: str  # confirmed_transfer | category | unknown_category
    key: str | None
    label: str
    count: int
    debit_paise: int
    credit_paise: int


class ExcludedOut(BaseModel):
    count: int
    debit_paise: int  # debits and credits are not netted
    credit_paise: int
    lines: list[ExcludedLineOut]


class PendingOut(BaseModel):
    count: int  # suggested transfers with a row in the period, not yet applied
    amount_paise: int


class MissingOut(BaseModel):
    date_from: str
    date_to: str


class AccountCoverageOut(BaseModel):
    account_id: int
    account_name: str
    last_covered: str | None
    missing: list[MissingOut]  # dates of the period no statement covers


class MonthAccountOut(BaseModel):
    account_id: int
    name: str
    spend_paise: int
    income_paise: int
    invested_paise: int  # money put in


class MonthOut(BaseModel):
    month: str  # YYYY-MM
    date_from: str  # the days of the month the range holds
    date_to: str
    spend_paise: int
    spend_count: int
    income_paise: int
    income_count: int
    invested_paise: int  # money put in
    invested_count: int
    accounts: list[MonthAccountOut]  # the same figures by account, those with none left out
    days: int  # the days of the month the range holds
    covered_days: int  # of them, those every statement account has a statement for
    coverage: str  # full | partial | none; none: no statement covers any of the days, so zeros are not data


class MonthlyOut(BaseModel):
    months: list[MonthOut]


class SummaryOut(BaseModel):
    date_from: str
    date_to: str
    has_imports: bool  # false: nothing is imported yet
    income: GroupOut
    expense: GroupOut
    investment: InvestmentOut
    excluded: ExcludedOut
    pending: PendingOut
    coverage: list[AccountCoverageOut]
    unknown_category: list[ExcludedLineOut]  # rows whose category key is not in categories.yaml; in no total


def _group(g: Group) -> GroupOut:
    return GroupOut(total_paise=g.total_paise, count=g.count,
                    lines=[LineOut(key=ln.key, label=ln.label, count=ln.count, amount_paise=ln.amount_paise,
                                   pending_count=ln.pending_count, pending_paise=ln.pending_paise)
                           for ln in g.lines])


def _invested(g: Group) -> InvestedOut:
    return InvestedOut(**_group(g).model_dump(),
                       payees=[PayeeLineOut(party_id=p.party_id, name=p.name, count=p.count,
                                            amount_paise=p.amount_paise) for p in g.payees])


@router.get("/summary", response_model=SummaryOut)
def summary(conn: Conn, date_from: date | None = None, date_to: date | None = None,
            account_id: int | None = None) -> SummaryOut:
    """Totals for a period (this month so far when no dates are given; at most one year): income, investment and
    expense by category, what they leave out, suggested transfers still pending, and uncovered dates. With
    `account_id`, those of one account's rows."""
    try:
        s = reports.summary(conn, date_from, date_to, account_id)
    except ReportError as e:
        raise HTTPException(status_code=400, detail={"code": e.code, "message": str(e)}) from None
    return SummaryOut(
        date_from=s.date_from, date_to=s.date_to, has_imports=s.has_imports,
        income=_group(s.income), expense=_group(s.expense),
        investment=InvestmentOut(invested=_invested(s.investment.invested), redeemed=_group(s.investment.redeemed)),
        excluded=ExcludedOut(
            count=s.excluded.count, debit_paise=s.excluded.debit_paise, credit_paise=s.excluded.credit_paise,
            lines=[ExcludedLineOut(reason=ln.reason, key=ln.key, label=ln.label, count=ln.count,
                                   debit_paise=ln.debit_paise, credit_paise=ln.credit_paise)
                   for ln in s.excluded.lines]),
        pending=PendingOut(count=s.pending.count, amount_paise=s.pending.amount_paise),
        coverage=[AccountCoverageOut(account_id=a.account_id, account_name=a.account_name,
                                     last_covered=a.last_covered,
                                     missing=[MissingOut(date_from=r.period_from, date_to=r.period_to)
                                              for r in a.missing])
                  for a in s.coverage],
        unknown_category=[ExcludedLineOut(reason=ln.reason, key=ln.key, label=ln.label, count=ln.count,
                                          debit_paise=ln.debit_paise, credit_paise=ln.credit_paise)
                          for ln in s.unknown_category])


@router.get("/monthly", response_model=MonthlyOut)
def monthly(conn: Conn, date_from: date, date_to: date, account_id: int | None = None) -> MonthlyOut:
    """Spends, income and money put in for each calendar month from one date to another (two years at most). A month
    the range cuts short holds only its days in the range, and each month equals the summary of the same days. With `account_id`, one account's rows only."""
    try:
        months = reports.monthly(conn, date_from, date_to, account_id)
    except ReportError as e:
        raise HTTPException(status_code=400, detail={"code": e.code, "message": str(e)}) from None
    return MonthlyOut(months=[
        MonthOut(**{**m.__dict__, "accounts": [MonthAccountOut(**a.__dict__) for a in m.accounts]}) for m in months])

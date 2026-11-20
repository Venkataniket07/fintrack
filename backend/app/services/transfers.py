"""Transfers between the user's own accounts: the matcher, and the user's decisions on what it
suggests. The matcher only suggests. Confirming, rejecting and linking by hand are the user's actions, and each
can be undone: unlink returns a matcher link to its suggestion, restore returns a rejected one."""

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from app import categorize
from app.narration import parse
from app.repo import accounts, parties
from app.repo import links as link_repo
from app.repo import transactions as txn_repo
from app.repo import transfers as repo
from app.repo.accounts import Account
from app.repo.db import Connection, transaction
from app.repo.transactions import Transaction
from app.repo.transfers import Link, LinkConflict, NewLink
from app.services import categories as category_service
from app.services import links as link_service
from app.transfer_match import (
    Identity, Leg, Reason, cash_reason, find_pairs, is_cash_in, is_cash_out, is_sweep, near_misses as _near_misses,
    pair_score, reasons_for, sweep_reason,
)

log = logging.getLogger(__name__)

SWEEP_SCORE = 90  # a `SWEEP TFR DR` row and the account's only deposit: the narration says it outright
CASH_SCORE = 70  # the rail says cash moved; that it is the user's own cash account is the one assumption
SAMPLE_SIZE = 50  # pairs the user is asked about in all; enough to pick a direction, about 15 minutes
CASH_FROM_KINDS = ("savings", "current")  # a card cash advance is borrowing, not own money moving


class TransferError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "transfer_not_found"


class TransferNotFound(TransferError):
    code = "transfer_not_found"


class TransactionNotFound(TransferError):
    code = "transaction_not_found"


class AccountNotFound(TransferError):
    code = "account_not_found"


class NotSuggested(TransferError):
    code = "not_suggested"


class NotConfirmed(TransferError):
    code = "not_confirmed"


class NotRejected(TransferError):
    code = "not_rejected"


class AlreadyLinked(TransferError):
    code = "already_linked"


class InvalidLink(TransferError):
    code = "invalid_link"


class SameAccount(TransferError):
    code = "same_account"


class WrongDirection(TransferError):
    code = "wrong_direction"


class AmountMismatch(TransferError):
    code = "amount_mismatch"


class NotANearMiss(TransferError):
    code = "not_a_near_miss"


class AlreadyAnswered(TransferError):
    code = "already_answered"


class InvalidAnswer(TransferError):
    code = "invalid_answer"


class NotAnswered(TransferError):
    code = "not_answered"


class NotANo(TransferError):
    code = "not_a_no"


class NotOffered(TransferError):
    code = "not_offered"


@dataclass(frozen=True)
class MatchResult:
    suggested: int  # two-sided pairs added
    sweeps: int  # one-sided SBI sweep links added
    cash: int = 0  # one-sided links between a bank row and the cash account added


@dataclass(frozen=True)
class Side:
    account_id: int
    account_name: str
    txn: Transaction | None  # None: this leg is an account with no statement row
    bank: str | None = None  # the account's bank profile; None for cash
    last4: str | None = None  # the last four digits of its masked number


@dataclass(frozen=True)
class LinkView:
    link: Link
    debit: Side
    credit: Side
    reasons: tuple[Reason, ...]


@dataclass(frozen=True)
class MissedPair:
    debit: Side
    credit: Side
    days_apart: int
    score: int  # 0..100, from the amount, the days apart and the channel: no evidence, so never high


@dataclass(frozen=True)
class MissedPage:
    items: list[MissedPair]
    answered: int
    size: int  # answered and still-open pairs together never pass this


@dataclass(frozen=True)
class OwnVpaOffer:
    alias_id: int
    vpa: str
    payee_id: int  # the payee that holds the ID; it keeps it whatever the answer
    payee_name: str
    transfers: int  # confirmed transfers with a row that names it
    last_date: str  # of the latest such row


@dataclass(frozen=True)
class OwnPayeeOffer:
    payee_id: int
    payee_name: str
    transfers: int  # confirmed transfers with a row that names one of its UPI IDs
    last_date: str  # of the latest such row


@dataclass(frozen=True)
class OwnVpaAnswer:
    save_id: int | None  # a yes: the save to undo; a no: None
    alias_ids: list[int] = field(default_factory=list)  # a payee's no: the UPI IDs it was kept for, which undo it


@dataclass(frozen=True)
class LinkPage:
    items: list[LinkView]
    total: int  # links with the status asked for
    counts: dict[str, int]  # links by status: suggested, confirmed, rejected
    limit: int
    offset: int
    last_checked: str | None = None  # when transfers were last searched for


def identity(conn: Connection) -> Identity:
    """The user's confirmed names and VPAs: their own aliases, and the UPI IDs they own in the clue-owner list (a yes
    to "is this your own?", a payee marked as yours). An ID a person owns is never the user's. A holder name a
    statement printed but the user has not confirmed is not evidence."""
    me = parties.get_self_party(conn).id
    aliases = parties.list_aliases(conn, me)
    return Identity(frozenset(a.value for a in aliases if a.kind == "name"),
                    frozenset(a.value for a in aliases if a.kind == "vpa") | frozenset(link_repo.owned_vpas(conn, me)))


def _leg(t: Transaction, account_no: str | None) -> Leg:
    channel = t.channel or parse(t.narration).channel  # the stored one is set at import; a bare row has none
    return Leg(t.id, t.account_id, t.direction, t.txn_date, t.amount_paise, t.narration, channel, account_no)


def run_matcher(conn: Connection) -> MatchResult:
    """Suggest links for rows that are in no live link. Safe to run again: a row already linked, and a pair or
    sweep the user rejected, are left out, so a re-run adds nothing it added before. Never confirms."""
    free = repo.matchable_rows(conn, cash=len(repo.cash_accounts(conn)) == 1)  # what _cash_links needs a single account for
    legs = [_leg(f.txn, f.account_no) for f in free]
    cash_legs = [leg for leg, f in zip(legs, free) if f.account_kind in CASH_FROM_KINDS]
    sweeps = [leg for leg in legs if is_sweep(leg)]
    swept = {leg.id for leg in sweeps}
    debits = {leg.id: leg for leg in legs if leg.direction == "debit" and leg.id not in swept}
    credits = {leg.id: leg for leg in legs if leg.direction == "credit"}
    new: list[NewLink] = []
    for m in find_pairs(debits.values(), credits.values(), identity(conn), repo.rejected_pairs(conn)):
        d, c = debits[m.debit_id], credits[m.credit_id]
        new.append(NewLink(d.amount_paise, d.account_id, d.id, c.account_id, c.id, "suggested", "matcher", m.score))
    pairs = len(new)
    deposits = repo.deposits_by_parent(conn)
    rejected = repo.rejected_one_sided(conn)
    for leg in sweeps:
        found = deposits.get(leg.account_id, [])
        if len(found) == 1 and (leg.id, found[0]) not in rejected:  # with several deposits, which one is not known
            new.append(NewLink(leg.amount_paise, leg.account_id, leg.id, found[0], None, "suggested", "matcher",
                               SWEEP_SCORE))
    sweep_count = len(new) - pairs
    new.extend(_cash_links(conn, cash_legs))
    if new:
        repo.insert_links(conn, new)
    repo.set_checked(conn)
    return MatchResult(pairs, sweep_count, len(new) - pairs - sweep_count)


def near_misses(conn: Connection) -> list[tuple[Transaction, Transaction]]:
    """Debit and credit rows in no live link that meet every matching rule but have no evidence of being the
    user's own money, by debit id then credit id. A pair already rejected is left out."""
    free = repo.matchable_rows(conn, cash=False)
    rows = {f.txn.id: f.txn for f in free}
    legs = [_leg(f.txn, f.account_no) for f in free]
    swept = {leg.id for leg in legs if is_sweep(leg)}
    debits = [leg for leg in legs if leg.direction == "debit" and leg.id not in swept]
    credits = [leg for leg in legs if leg.direction == "credit"]
    return [(rows[d.id], rows[c.id]) for d, c in _near_misses(debits, credits, identity(conn), repo.rejected_pairs(conn))]


def missed_sample(conn: Connection, size: int = SAMPLE_SIZE) -> list[tuple[Transaction, Transaction]]:
    """The near-miss pairs the user is asked about, so that answered and still-open pairs together make `size`.
    Pairs come in a fixed order that follows neither date nor id (a hash of the two ids), so the same data
    always gives the same questions and the sample does not lean to old or new rows. A row is in one pair at
    most, taken in that order. A pair already answered is left out. Only pairs dated on the same day are asked;
    the others stay near misses, and can still be answered if asked for directly."""
    answered = repo.labelled_pairs(conn, repo.MISSED_TRANSFER)
    ordered = sorted((p for p in near_misses(conn)
                      if p[0].txn_date == p[1].txn_date and (p[0].id, p[1].id) not in answered),
                     key=lambda p: hashlib.sha1(f"{p[0].id}:{p[1].id}".encode()).hexdigest())
    used: set[int] = set()
    picked: list[tuple[Transaction, Transaction]] = []
    for d, c in ordered:
        if len(picked) >= size - len(answered):
            break
        if d.id not in used and c.id not in used:
            used.update((d.id, c.id))
            picked.append((d, c))
    return picked


def answered_count(conn: Connection) -> int:
    return repo.label_count(conn, repo.MISSED_TRANSFER)


def missed_page(conn: Connection) -> MissedPage:
    accts = {a.id: a for a in accounts.list_accounts(conn)}
    ident = identity(conn)
    items = [MissedPair(Side(d.account_id, accts[d.account_id].name, d), Side(c.account_id, accts[c.account_id].name, c),
                        abs((date.fromisoformat(d.txn_date) - date.fromisoformat(c.txn_date)).days),
                        pair_score(_leg(d, accts[d.account_id].account_no_masked),
                                   _leg(c, accts[c.account_id].account_no_masked), ident))
             for d, c in missed_sample(conn)]
    return MissedPage(items, answered_count(conn), SAMPLE_SIZE)


def answer_missed(conn: Connection, debit_id: int, credit_id: int, answer: str) -> LinkView | None:
    """The user's answer on a near-miss pair. "yes": the two rows are one transfer, linked by hand and confirmed
    at once, and the answer is kept; "no": only the answer is kept, so the pair is not asked about again unless the user
    takes the no back (`undo_missed_no`). Skipping is not an answer and is not stored. A yes is for good: unlinking later
    does not reopen the question. Nothing else changes."""
    if answer not in ("yes", "no"):
        raise InvalidAnswer('The answer must be "yes" or "no".')
    if (debit_id, credit_id) in repo.labelled_pairs(conn, repo.MISSED_TRANSFER):
        raise AlreadyAnswered("You have already answered for this pair.")
    if not any((d.id, c.id) == (debit_id, credit_id) for d, c in near_misses(conn)):
        raise NotANearMiss("These two rows are not a pair that can be linked.")
    with transaction(conn):
        view = link_manually(conn, debit_id, credit_id) if answer == "yes" else None
        if not repo.insert_label(conn, repo.MISSED_TRANSFER, debit_id, credit_id, answer):
            raise AlreadyAnswered("You have already answered for this pair.")  # rolls the link back too
    return view


def undo_missed_no(conn: Connection, debit_id: int, credit_id: int) -> None:
    """Take back a "no" on a pair: it is asked about again if it is still a near miss. A yes has its own undo (unlink)."""
    with transaction(conn):
        answer = repo.pair_answer(conn, repo.MISSED_TRANSFER, debit_id, credit_id)
        if answer is None:
            raise NotAnswered("That pair has no answer to take back.")
        if answer != "no":
            raise NotANo("Only a No can be taken back here. Unlink a Yes from the Confirmed tab.")
        repo.delete_pair_label(conn, repo.MISSED_TRANSFER, debit_id, credit_id)


def _vpas_on_confirmed(conn: Connection) -> dict[str, tuple[set[int], str]]:
    """Each UPI ID named on a row of a confirmed transfer between two statements: the links it is on and the date of
    the latest such row."""
    seen: dict[str, tuple[set[int], str]] = {}
    for link_id, t in repo.confirmed_pair_rows(conn):
        vpa = parse(t.narration).vpa
        if vpa:
            vpa = parties.normalise_alias("vpa", vpa)
            ids, last = seen.get(vpa, (set(), ""))
            seen[vpa] = (ids | {link_id}, max(last, t.txn_date))
    return seen


def own_vpa_offers(conn: Connection) -> list[OwnVpaOffer]:
    """The UPI IDs named on the rows of the user's confirmed transfers between two statements, to ask "is this your
    own?", the ones seen on most transfers first. An ID the user said no to, one anyone owns already, and one a
    person holds are left out, so a person's clue is never read as the user's. Writes nothing."""
    seen = _vpas_on_confirmed(conn)
    said_no = {a for a, answer in repo.alias_answers(conn, repo.OWN_VPA).items() if answer == "no"}
    offers: list[OwnVpaOffer] = []
    for vpa, (link_ids, last) in seen.items():
        alias = parties.find_alias(conn, "vpa", vpa)
        if alias is None or alias.id in said_no or link_repo.owner_of(conn, alias.id) is not None:
            continue
        payee = parties.get_party(conn, parties.resolve(conn, alias.party_id))
        if payee is not None and payee.kind not in ("self", "person"):
            offers.append(OwnVpaOffer(alias.id, vpa, payee.id, payee.name, len(link_ids), last))
    return sorted(offers, key=lambda o: (-o.transfers, o.vpa))


def _own_payee_candidates(conn: Connection) -> dict[int, tuple[set[int], set[int], str]]:
    """For each payee a confirmed transfer names through a UPI ID, and that may be the user: its UPI IDs (seen on a
    transfer or held now), the transfers it is on, and the date of the latest one. A payee that is the user or a
    person, one already marked as the user's, one with a UPI ID the user said no to, and one with a UPI ID a person
    owns are left out: the last two would be refused by the mark, and a person's clue is never read as the user's."""
    me = parties.get_self_party(conn).id
    said_no = {a for a, answer in repo.alias_answers(conn, repo.OWN_VPA).items() if answer == "no"}
    found: dict[int, tuple[set[int], set[int], str]] = {}
    out_of_reach: set[int] = set()
    for vpa, (link_ids, last) in _vpas_on_confirmed(conn).items():
        alias = parties.find_alias(conn, "vpa", vpa)
        if alias is None:
            continue
        payee = parties.get_party(conn, parties.resolve(conn, alias.party_id))
        if payee is None or payee.kind in ("self", "person") or payee.id in out_of_reach:
            continue
        if payee.id not in found:
            if link_repo.is_marked_mine(conn, payee.id):
                out_of_reach.add(payee.id)
                continue
            found[payee.id] = (set(), set(), "")
        ids, links, latest = found[payee.id]
        ids.add(alias.id)
        ids.update(a.id for a in parties.list_aliases(conn, payee.id) if a.kind == "vpa")
        found[payee.id] = (ids, links | link_ids, max(latest, last))
    for payee_id in list(found):
        ids = found[payee_id][0]
        if any(a in said_no or link_repo.owner_of(conn, a) not in (None, me) for a in ids):
            del found[payee_id]
    return found


def own_payee_offers(conn: Connection) -> list[OwnPayeeOffer]:
    """The payees on the user's confirmed transfers between two statements, to ask "is this you?", the ones seen on
    most transfers first. Writes nothing."""
    offers: list[OwnPayeeOffer] = []
    for payee_id, (_, links, last) in _own_payee_candidates(conn).items():
        payee = parties.get_party(conn, payee_id)
        if payee is not None:
            offers.append(OwnPayeeOffer(payee.id, payee.name, len(links), last))
    return sorted(offers, key=lambda o: (-o.transfers, o.payee_name.casefold(), o.payee_id))


def answer_own_payee(conn: Connection, payee_id: int, answer: str) -> OwnVpaAnswer:
    """The user's answer on an offered payee. "yes": the payee is marked as the user's own, as in People, and the
    answer can be undone with the save it returns. "no": every UPI ID of the payee is kept as not the user's, so it is
    not offered again, even for an ID it gains later, until `undo_own_payee_no` is given the IDs this returns.
    Skipping is not an answer and is not stored."""
    if answer not in ("yes", "no"):
        raise InvalidAnswer('The answer must be "yes" or "no".')
    with transaction(conn):
        found = _own_payee_candidates(conn).get(payee_id)
        if found is None:
            raise NotOffered("That payee is not on the list. Reload it.")
        if answer == "yes":
            return OwnVpaAnswer(link_service.mark_mine(conn, payee_id).save_id)
        for alias_id in found[0]:
            repo.set_alias_answer(conn, repo.OWN_VPA, alias_id, "no")
    return OwnVpaAnswer(None, sorted(found[0]))


def undo_own_payee_no(conn: Connection, alias_ids: Sequence[int]) -> int:
    """Take back the no on these UPI IDs, so their payee is offered again. An ID without a no is left alone. Returns
    how many were put back."""
    with transaction(conn):
        return repo.delete_alias_no(conn, repo.OWN_VPA, alias_ids)


def answer_own_vpa(conn: Connection, alias_id: int, answer: str) -> OwnVpaAnswer:
    """The user's answer on an offered UPI ID. "yes": the ID is theirs, in the clue-owner list, and the answer is kept.
    "no": only the answer is kept, so the ID is never offered again. Skipping is not an answer and is not stored. A yes
    can be undone with the save it returns, after which the ID is offered again; a no is for good."""
    if answer not in ("yes", "no"):
        raise InvalidAnswer('The answer must be "yes" or "no".')
    with transaction(conn):
        if repo.alias_answers(conn, repo.OWN_VPA).get(alias_id) == "no":
            raise AlreadyAnswered("You have already said this UPI ID is not yours.")
        if not any(o.alias_id == alias_id for o in own_vpa_offers(conn)):
            raise NotOffered("That UPI ID is not on the list. Reload it.")
        save_id = link_service.own_vpa(conn, alias_id) if answer == "yes" else None
        repo.set_alias_answer(conn, repo.OWN_VPA, alias_id, answer)
    return OwnVpaAnswer(save_id)


def _cash_links(conn: Connection, legs: list[Leg]) -> list[NewLink]:
    """ATM withdrawals and cash deposits against the user's cash account, which has no statement rows. With
    several cash accounts, which one is not known, so nothing is suggested."""
    cash = repo.cash_accounts(conn)
    if len(cash) != 1:
        return []
    account = cash[0]
    rejected_out = repo.rejected_one_sided(conn)
    rejected_in = repo.rejected_one_sided_credits(conn)
    new: list[NewLink] = []
    for leg in legs:
        if is_cash_out(leg) and (leg.id, account) not in rejected_out:
            new.append(NewLink(leg.amount_paise, leg.account_id, leg.id, account, None, "suggested", "matcher",
                               CASH_SCORE))
        elif is_cash_in(leg) and (leg.id, account) not in rejected_in:
            new.append(NewLink(leg.amount_paise, account, None, leg.account_id, leg.id, "suggested", "matcher",
                               CASH_SCORE))
    return new


def after_import(conn: Connection, import_id: int) -> bool:
    """Post-import hook. A failure is logged and does not hide the import that triggered it; False says it failed."""
    return _quietly(conn, "import")


def after_undo(conn: Connection, import_id: int) -> bool:
    """Post-undo hook. The undo has already removed every link on the rows it removed (repo undo_import);
    the rows those links held are free again, so they are matched afresh."""
    return _quietly(conn, "undo")


def _quietly(conn: Connection, after: str) -> bool:
    try:
        run_matcher(conn)
    except Exception:
        log.exception("transfer matcher failed after an %s", after)
        return False
    return True


def _side(conn: Connection, names: dict[int, Account], account_id: int, txn_id: int | None) -> Side:
    txn = None if txn_id is None else txn_repo.get_transaction(conn, txn_id)
    a = names[account_id]
    return Side(account_id, a.name, txn, a.bank, a.account_no_masked[-4:] if a.account_no_masked else None)


def _view(conn: Connection, link: Link, accts: dict[int, Account], ident: Identity) -> LinkView:
    debit = _side(conn, accts, link.debit_account_id, link.debit_txn_id)
    credit = _side(conn, accts, link.credit_account_id, link.credit_txn_id)
    reasons: list[Reason] = []
    if link.source == "manual":
        reasons.append(Reason("manual", "Linked by you."))
    if debit.txn is not None and credit.txn is not None:
        reasons.extend(reasons_for(_leg(debit.txn, accts[link.debit_account_id].account_no_masked),
                                   _leg(credit.txn, accts[link.credit_account_id].account_no_masked), ident))
    elif debit.txn is not None and is_sweep(_leg(debit.txn, None)):
        reasons.append(sweep_reason())
    elif debit.txn is not None and is_cash_out(_leg(debit.txn, None)):
        reasons.append(cash_reason(True))
    elif credit.txn is not None and is_cash_in(_leg(credit.txn, None)):
        reasons.append(cash_reason(False))
    else:
        reasons.append(Reason("one_sided", "One side is an account with no statement rows."))
    return LinkView(link, debit, credit, tuple(reasons))


def _views(conn: Connection, links: list[Link]) -> list[LinkView]:
    accts = {a.id: a for a in accounts.list_accounts(conn)}
    ident = identity(conn)
    return [_view(conn, link, accts, ident) for link in links]


def list_links(conn: Connection, status: str, limit: int, offset: int) -> LinkPage:
    links, total = repo.list_links(conn, status, limit, offset)
    return LinkPage(_views(conn, links), total, repo.link_counts(conn), limit, offset, repo.last_checked(conn))


def get_link(conn: Connection, link_id: int) -> LinkView:
    link = repo.get_link(conn, link_id)
    if link is None:
        raise TransferNotFound("That transfer link no longer exists.")
    return _views(conn, [link])[0]


def live_links(conn: Connection, txn_ids: list[int]) -> dict[int, tuple[int, str]]:
    """For rows in a suggested or confirmed link: (link id, status). Lets a transaction list mark its rows."""
    return repo.live_links(conn, txn_ids)


def _require(conn: Connection, link_id: int) -> Link:
    link = repo.get_link(conn, link_id)
    if link is None:
        raise TransferNotFound("That transfer link no longer exists.")
    return link


def confirm(conn: Connection, link_id: int) -> LinkView:
    link = _require(conn, link_id)
    with transaction(conn):
        if link.status != "suggested" or not repo.set_status(conn, link_id, "suggested", "confirmed"):
            raise NotSuggested("Only a suggested transfer can be confirmed.")
        category_service.mark_confirmed_transfer(conn, _legs(link), categorize.active_categories())
    return get_link(conn, link_id)


def _legs(link: Link) -> list[int]:
    return [t for t in (link.debit_txn_id, link.credit_txn_id) if t is not None]


def reject(conn: Connection, link_id: int) -> LinkView:
    link = _require(conn, link_id)
    if link.status != "suggested" or not repo.set_status(conn, link_id, "suggested", "rejected"):
        raise NotSuggested("Only a suggested transfer can be rejected.")
    return get_link(conn, link_id)


def unlink(conn: Connection, link_id: int) -> LinkView | None:
    """Undo a confirmation. A link the matcher suggested goes back to being a suggestion; one the user made by
    hand is removed (None). The rows are free of any confirmed transfer either way."""
    link = _require(conn, link_id)
    if link.status != "confirmed":
        raise NotConfirmed("Only a confirmed transfer can be unlinked.")
    with transaction(conn):
        if link.source == "manual":
            if not repo.delete_link(conn, link_id):
                raise NotConfirmed("Only a confirmed transfer can be unlinked.")
        elif not repo.set_status(conn, link_id, "confirmed", "suggested"):
            raise NotConfirmed("Only a confirmed transfer can be unlinked.")
        category_service.release_confirmed_transfer(conn, _legs(link), categorize.active_categories())
    return None if link.source == "manual" else get_link(conn, link_id)


def restore(conn: Connection, link_id: int) -> LinkView:
    """Undo a rejection: the link is a suggestion again, unless one of its rows has been linked since."""
    link = _require(conn, link_id)
    if link.status != "rejected":
        raise NotRejected("Only a rejected transfer can be restored.")
    try:
        done = repo.set_status(conn, link_id, "rejected", "suggested")
    except LinkConflict:
        raise AlreadyLinked("A row of this transfer has been linked to something else since. "
                            "Unlink that first.") from None
    if not done:
        raise NotRejected("Only a rejected transfer can be restored.")
    return get_link(conn, link_id)


def _txn(conn: Connection, txn_id: int) -> Transaction:
    t = txn_repo.get_transaction(conn, txn_id)
    if t is None:
        raise TransactionNotFound("That transaction no longer exists.")
    return t


def link_manually(conn: Connection, txn_id: int, other_txn_id: int | None = None,
                  account_id: int | None = None) -> LinkView:
    """The user links a row to the opposite row of another account, or to an own account that has no
    statement (a deposit, cash). It is confirmed at once: it is the user's own decision. The matcher's
    3-day window does not apply. A row that is already in a suggested or confirmed link is refused."""
    if (other_txn_id is None) == (account_id is None):
        raise InvalidLink("Choose either the other transaction or an account.")
    t = _txn(conn, txn_id)
    other: Transaction | None = None
    if other_txn_id is not None:
        other = _txn(conn, other_txn_id)
        if other.direction == t.direction:
            raise WrongDirection("One row must be a debit and the other a credit.")
        if other.amount_paise != t.amount_paise:
            raise AmountMismatch("The two rows must have the same amount.")
        other_account = other.account_id
    else:
        assert account_id is not None
        if accounts.get_account(conn, account_id) is None:
            raise AccountNotFound("That account does not exist.")
        other_account = account_id
    if other_account == t.account_id:
        raise SameAccount("A transfer needs two different accounts.")
    held = repo.live_links(conn, [txn_id] if other is None else [txn_id, other.id])
    if held:
        status = next(iter(held.values()))[1]
        raise AlreadyLinked("That row already has a suggested transfer. Confirm or reject it first." if status == "suggested"
                            else "That row is already in a confirmed transfer. Unlink it first.")
    d_txn, c_txn = (t, other) if t.direction == "debit" else (other, t)
    d_account = t.account_id if t.direction == "debit" else other_account
    c_account = other_account if t.direction == "debit" else t.account_id
    try:
        with transaction(conn):
            (link_id,) = repo.insert_links(conn, [NewLink(
                t.amount_paise, d_account, None if d_txn is None else d_txn.id, c_account,
                None if c_txn is None else c_txn.id, "confirmed", "manual", None)])
            category_service.mark_confirmed_transfer(
                conn, [x.id for x in (d_txn, c_txn) if x is not None], categorize.active_categories())
    except LinkConflict:
        raise AlreadyLinked("That row was linked to something else a moment ago.") from None
    return get_link(conn, link_id)

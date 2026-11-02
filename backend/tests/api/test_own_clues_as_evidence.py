"""The matcher reads the UPI IDs the user owns (a yes to "is this your own?", a payee marked as yours) as evidence that
a transfer is their own money, and never the IDs a person owns. All data is invented."""

import sqlite3

from app.repo import links as links_repo
from app.repo import parties
from app.repo import transactions as txn_repo
from app.services import counterparties
from app.services import links as link_service
from app.services import transfers as service
from tests.api.test_own_upi_ids import IN, MINE, OTHER, OUT, accounts, alias_of, holder, transfer
from tests.repo.conftest import add_link, add_party, add_txn, count

AMOUNT = 250_000


def pair(db: sqlite3.Connection, vpa: str, day: int = 10, credit_vpa: str | None = None) -> tuple[int, int, int, int]:
    """A debit naming `vpa` on one account and a credit of the same amount on another that names nobody the user owns,
    both resolved as an import resolves them. (savings, current, debit id, credit id)"""
    sav, cur = accounts(db)
    d = add_txn(db, sav, "debit", AMOUNT, f"2026-03-{day:02d}", narration=OUT.format(vpa=vpa, n=day))
    c = add_txn(db, cur, "credit", AMOUNT, f"2026-03-{day:02d}", narration=IN.format(vpa=credit_vpa or "zz.stranger@oktest", n=day))
    counterparties.resolve_rows(db, [t for i in (d, c) if (t := txn_repo.get_transaction(db, i)) is not None])
    return sav, cur, d, c


def say_yes(db: sqlite3.Connection, vpa: str) -> int:
    return link_service.own_vpa(db, alias_of(db, vpa))


def test_nothing_is_suggested_before_the_user_says_the_id_is_theirs(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    assert service.run_matcher(db) == service.MatchResult(0, 0)
    assert service.identity(db).vpas == frozenset()


def test_a_pair_naming_an_id_the_user_owns_is_suggested_with_the_reason_and_never_confirmed(db: sqlite3.Connection) -> None:
    _, _, d, c = pair(db, MINE)
    say_yes(db, MINE)
    assert service.run_matcher(db) == service.MatchResult(1, 0)
    (view,) = service.list_links(db, "suggested", 10, 0).items
    assert (view.link.debit_txn_id, view.link.credit_txn_id, view.link.status) == (d, c, "suggested")
    assert [r.code for r in view.reasons if r.points] == ["amount", "date", "own_vpa", "channel"]
    assert view.link.score == sum(r.points for r in view.reasons)


def test_the_id_on_the_credit_side_counts_the_same(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    d = add_txn(db, sav, "debit", AMOUNT, "2026-03-10", narration=OUT.format(vpa="zz.stranger@oktest", n=1))
    c = add_txn(db, cur, "credit", AMOUNT, "2026-03-10", narration=IN.format(vpa=MINE, n=1))
    counterparties.resolve_rows(db, [t for i in (d, c) if (t := txn_repo.get_transaction(db, i)) is not None])
    say_yes(db, MINE)
    assert service.run_matcher(db).suggested == 1


def test_an_id_held_by_a_payee_can_be_owned_and_the_payee_is_unchanged(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    payee = holder(db, MINE)
    say_yes(db, MINE)
    assert holder(db, MINE) == payee and service.run_matcher(db).suggested == 1


def test_a_payee_marked_as_yours_gives_its_ids_as_evidence(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    link_service.mark_mine(db, holder(db, MINE))
    assert service.identity(db).vpas == frozenset({MINE})
    assert service.run_matcher(db).suggested == 1


def test_an_id_a_person_owns_is_not_evidence(db: sqlite3.Connection) -> None:
    pair(db, OTHER)
    person = add_party(db, "Test Person One", "person")
    save = links_repo.create_save(db, "link", person)
    links_repo.set_owner(db, alias_of(db, OTHER), person, save)
    assert service.identity(db).vpas == frozenset()
    assert service.run_matcher(db) == service.MatchResult(0, 0)


def test_an_id_held_by_a_person_payee_is_not_evidence_without_the_users_yes(db: sqlite3.Connection) -> None:
    pair(db, OTHER)
    db.execute("UPDATE party SET kind = 'person' WHERE id = ?", (holder(db, OTHER),))
    assert service.run_matcher(db) == service.MatchResult(0, 0)


def test_taking_the_yes_back_takes_the_evidence_back(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    save = say_yes(db, MINE)
    assert service.identity(db).vpas == frozenset({MINE})
    link_service.undo(db, save)
    assert service.identity(db).vpas == frozenset()
    assert service.run_matcher(db) == service.MatchResult(0, 0)


def test_a_no_is_no_evidence(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, None)
    service.answer_own_vpa(db, alias_of(db, MINE), "no")
    pair(db, MINE, day=20)
    assert service.identity(db).vpas == frozenset() and service.run_matcher(db) == service.MatchResult(0, 0)


def test_a_yes_through_the_offer_is_evidence(db: sqlite3.Connection) -> None:
    sav, cur = accounts(db)
    transfer(db, sav, cur, MINE, None)
    service.answer_own_vpa(db, alias_of(db, MINE), "yes")
    pair(db, MINE, day=20)
    assert service.run_matcher(db).suggested == 1


def test_a_pair_the_user_rejected_does_not_come_back(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db, MINE)
    say_yes(db, MINE)
    add_link(db, sav, cur, AMOUNT, d, c, "rejected")
    assert service.run_matcher(db) == service.MatchResult(0, 0)
    assert count(db, "transfer_link") == 1


def test_an_id_the_user_owns_does_not_make_an_unrelated_pair_a_suggestion(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    say_yes(db, MINE)
    pair(db, "zz.other@oktest", day=20)  # same amount, another account pair, naming nobody the user owns
    assert service.run_matcher(db).suggested == 1


def test_the_users_own_aliases_still_count(db: sqlite3.Connection) -> None:
    parties.add_alias(db, parties.get_self_party(db).id, "vpa", MINE, "manual")
    pair(db, MINE)
    assert service.identity(db).vpas == frozenset({MINE}) and service.run_matcher(db).suggested == 1


def test_an_id_the_user_owns_is_read_once_however_it_is_owned(db: sqlite3.Connection) -> None:
    pair(db, MINE)
    say_yes(db, MINE)
    parties.add_alias(db, parties.get_self_party(db).id, "vpa", "mine.alias@oktest", "manual")
    assert service.identity(db).vpas == frozenset({MINE, "mine.alias@oktest"})

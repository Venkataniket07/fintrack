"""/api/transfers: list with reasons, match, confirm, reject, unlink, restore, manual links. Invented data."""

import sqlite3
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.repo import parties
from app.repo import transactions as txn_repo
from tests.api.test_transactions_api import error
from tests.repo.conftest import add_account, add_link, add_txn, count

OWN = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
STRANGER = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"
SWEEP = "SWEEP TFR DR   00000001 TO 00001 TESTBR"


class Pair:
    def __init__(self, db: sqlite3.Connection) -> None:
        self.sav = add_account(db)
        self.cur = add_account(db, "current", "Test Current", "indian_bank")
        self.d = add_txn(db, self.sav, "debit", 250000, "2026-03-10", narration=OWN)
        self.c = add_txn(db, self.cur, "credit", 250000, "2026-03-11", narration=STRANGER)


@pytest.fixture
def pair(db: sqlite3.Connection) -> Pair:
    return Pair(db)


def own_name(db: sqlite3.Connection) -> None:
    parties.add_alias(db, parties.get_self_party(db).id, "name", "Test Owner Name", "manual")


def suggested(db: sqlite3.Connection, p: Pair, status: str = "suggested") -> int:
    return add_link(db, p.sav, p.cur, 250000, p.d, p.c, status)


def listing(client: TestClient, status: str = "suggested", **params: object) -> dict[str, Any]:
    r = client.get("/api/transfers", params={"status": status, **params})
    assert r.status_code == 200, r.text
    return r.json()


def post(client: TestClient, path: str, **body: object) -> Any:
    return client.post(f"/api/transfers{path}", json=body or None)


def test_every_route_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transfers").status_code == 401
    assert anon.post("/api/transfers/match").status_code == 401
    assert anon.post("/api/transfers/1/confirm").status_code == 401
    assert anon.post("/api/transfers", json={}).status_code == 401


def test_an_empty_database_lists_nothing(client: TestClient) -> None:
    assert listing(client) == {"items": [], "total": 0, "counts": {"suggested": 0, "confirmed": 0, "rejected": 0},
                               "limit": 100, "offset": 0, "last_checked": None}


def test_a_suggestion_is_listed_with_both_rows_accounts_and_reasons(client: TestClient, db: sqlite3.Connection,
                                                                    pair: Pair) -> None:
    own_name(db)
    link = suggested(db, pair)
    body = listing(client)
    (item,) = body["items"]
    assert item["id"] == link and (item["status"], item["source"], item["amount_paise"]) == ("suggested", "matcher", 250000)
    assert item["decided_at"] is None and item["score"] == 80
    assert (item["debit"]["account_id"], item["debit"]["account_name"]) == (pair.sav, "Test Savings")
    assert item["debit"]["transaction"]["id"] == pair.d and item["credit"]["transaction"]["id"] == pair.c
    assert item["debit"]["transaction"]["amount_paise"] == 250000
    codes = [r["code"] for r in item["reasons"]]
    assert codes[:2] == ["amount", "date"] and "own_name" in codes
    assert all(r["text"] for r in item["reasons"])
    assert body["counts"] == {"suggested": 1, "confirmed": 0, "rejected": 0}


def test_the_reasons_name_no_party_amount_or_number(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    own_name(db)
    suggested(db, pair)
    text = " ".join(r["text"] for r in listing(client)["items"][0]["reasons"]).lower()
    assert "test owner" not in text and "0002" not in text and "2,500" not in text and "250000" not in text


def test_a_sweep_link_has_no_credit_row_and_says_why(client: TestClient, db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    mod = add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)
    t = add_txn(db, sav, "debit", 15_500_000, "2026-09-17", narration=SWEEP)
    add_link(db, sav, mod, 15_500_000, t, None)
    (item,) = listing(client)["items"]
    assert item["credit"] == {"account_id": mod, "account_name": "Test SBI MOD", "bank": "sbi", "last4": "0001", "transaction": None}
    assert [r["code"] for r in item["reasons"]] == ["sweep"]


def test_a_cash_link_has_no_row_on_the_cash_side_and_says_why(client: TestClient, db: sqlite3.Connection) -> None:
    sav = add_account(db)
    cash = add_account(db, "cash", "Test Cash", None)
    t = add_txn(db, sav, "debit", 500000, "2026-03-10", narration="ATM WDL 400000000001 TESTBR")
    assert post(client, "/match").json() == {"suggested": 0, "sweeps": 0, "cash": 1}
    (item,) = listing(client)["items"]
    assert item["credit"] == {"account_id": cash, "account_name": "Test Cash", "bank": None, "last4": "0001", "transaction": None}
    assert item["debit"]["transaction"]["id"] == t and item["status"] == "suggested"
    assert [r["code"] for r in item["reasons"]] == ["cash"]


def test_list_filters_by_status_and_pages(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    suggested(db, pair, "confirmed")
    for day in ("2026-04-01", "2026-04-02", "2026-04-03"):
        add_link(db, pair.sav, pair.cur, 500, add_txn(db, pair.sav, "debit", 500, day), add_txn(db, pair.cur, "credit", 500, day))
    page = listing(client, limit=2)
    assert page["total"] == 3 and len(page["items"]) == 2 and page["counts"]["confirmed"] == 1
    assert page["items"][0]["debit"]["transaction"]["txn_date"] == "2026-04-03"
    assert len(listing(client, limit=2, offset=2)["items"]) == 1
    assert [i["status"] for i in listing(client, "confirmed")["items"]] == ["confirmed"]


def test_bad_list_parameters_are_refused(client: TestClient) -> None:
    assert client.get("/api/transfers", params={"status": "maybe"}).status_code == 422
    assert client.get("/api/transfers", params={"limit": 0}).status_code == 422
    assert client.get("/api/transfers", params={"limit": 501}).status_code == 422


def test_match_suggests_and_reports_the_counts(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    own_name(db)
    r = post(client, "/match")
    assert r.status_code == 200 and r.json() == {"suggested": 1, "sweeps": 0, "cash": 0}
    assert post(client, "/match").json() == {"suggested": 0, "sweeps": 0, "cash": 0}
    assert listing(client)["total"] == 1


def test_confirm_makes_a_suggestion_confirmed(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair)
    r = post(client, f"/{link}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed" and r.json()["decided_at"] is not None


def test_reject_makes_it_rejected_and_the_matcher_leaves_it_alone(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    own_name(db)
    link = suggested(db, pair)
    assert post(client, f"/{link}/reject").json()["status"] == "rejected"
    assert post(client, "/match").json() == {"suggested": 0, "sweeps": 0, "cash": 0}
    assert listing(client, "rejected")["total"] == 1


@pytest.mark.parametrize("action", ["confirm", "reject"])
def test_only_a_suggestion_can_be_confirmed_or_rejected(client: TestClient, db: sqlite3.Connection, pair: Pair, action: str) -> None:
    link = suggested(db, pair, "confirmed")
    r = post(client, f"/{link}/{action}")
    assert r.status_code == 409 and error(r)["code"] == "not_suggested"


@pytest.mark.parametrize("action", ["confirm", "reject", "unlink", "restore"])
def test_an_unknown_link_is_404(client: TestClient, action: str) -> None:
    r = post(client, f"/999/{action}")
    assert r.status_code == 404 and error(r)["code"] == "transfer_not_found"


def test_unlinking_a_matcher_link_makes_it_a_suggestion_again(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair, "confirmed")
    r = post(client, f"/{link}/unlink")
    assert r.status_code == 200 and r.json()["link"]["status"] == "suggested" and r.json()["link"]["decided_at"] is None


def test_unlinking_a_manual_link_removes_it(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = post(client, "", transaction_id=pair.d, other_transaction_id=pair.c).json()["id"]
    r = post(client, f"/{link}/unlink")
    assert r.status_code == 200 and r.json() == {"link": None} and count(db, "transfer_link") == 0


def test_only_a_confirmed_link_can_be_unlinked(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair)
    r = post(client, f"/{link}/unlink")
    assert r.status_code == 409 and error(r)["code"] == "not_confirmed"


def test_restore_brings_a_rejected_link_back(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair, "rejected")
    r = post(client, f"/{link}/restore")
    assert r.status_code == 200 and r.json()["status"] == "suggested" and r.json()["decided_at"] is None


def test_only_a_rejected_link_can_be_restored(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair)
    r = post(client, f"/{link}/restore")
    assert r.status_code == 409 and error(r)["code"] == "not_rejected"


def test_restore_is_refused_when_a_row_is_linked_elsewhere(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair, "rejected")
    other = add_txn(db, pair.cur, "credit", 250000, "2026-03-12")
    add_link(db, pair.sav, pair.cur, 250000, pair.d, other, "confirmed")
    r = post(client, f"/{link}/restore")
    assert r.status_code == 409 and error(r)["code"] == "already_linked"
    assert listing(client, "rejected")["total"] == 1


def test_a_manual_link_between_two_rows_is_confirmed_at_once(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    r = post(client, "", transaction_id=pair.d, other_transaction_id=pair.c)
    assert r.status_code == 201
    body = r.json()
    assert (body["status"], body["source"], body["score"]) == ("confirmed", "manual", None)
    assert (body["debit"]["transaction"]["id"], body["credit"]["transaction"]["id"]) == (pair.d, pair.c)
    assert body["reasons"][0]["code"] == "manual"


def test_a_manual_link_works_from_the_credit_row_too(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    r = post(client, "", transaction_id=pair.c, other_transaction_id=pair.d)
    assert r.status_code == 201 and r.json()["debit"]["transaction"]["id"] == pair.d


def test_a_manual_link_ignores_the_three_day_window(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    far = add_txn(db, pair.cur, "credit", 250000, "2026-04-20")
    assert post(client, "", transaction_id=pair.d, other_transaction_id=far).status_code == 201


def test_a_one_sided_link_from_a_debit_to_an_account_with_no_statement(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    cash = add_account(db, "cash", "Test Wallet", None)
    r = post(client, "", transaction_id=pair.d, account_id=cash)
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "confirmed" and body["debit"]["transaction"]["id"] == pair.d
    assert body["credit"] == {"account_id": cash, "account_name": "Test Wallet", "bank": None, "last4": "0001", "transaction": None}
    assert body["amount_paise"] == 250000


def test_a_one_sided_link_from_a_credit_row(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    cash = add_account(db, "cash", "Test Wallet", None)
    r = post(client, "", transaction_id=pair.c, account_id=cash)
    assert r.status_code == 201
    assert r.json()["debit"] == {"account_id": cash, "account_name": "Test Wallet", "bank": None, "last4": "0001", "transaction": None}
    assert r.json()["credit"]["transaction"]["id"] == pair.c


@pytest.mark.parametrize("body, status, code", [
    ({}, 400, "invalid_link"),
    ({"other_transaction_id": 2, "account_id": 3}, 400, "invalid_link"),
    ({"other_transaction_id": 999}, 404, "transaction_not_found"),
    ({"account_id": 999}, 404, "account_not_found"),
])
def test_a_manual_link_needs_exactly_one_target(client: TestClient, pair: Pair, body: dict[str, int], status: int, code: str) -> None:
    r = client.post("/api/transfers", json={"transaction_id": pair.d, **body})
    assert r.status_code == status and error(r)["code"] == code


def test_an_unknown_row_is_404(client: TestClient, pair: Pair) -> None:
    r = client.post("/api/transfers", json={"transaction_id": 999, "other_transaction_id": pair.c})
    assert r.status_code == 404 and error(r)["code"] == "transaction_not_found"


def test_manual_link_refusals(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    same_side = add_txn(db, pair.cur, "debit", 250000, "2026-03-11")
    assert error(post(client, "", transaction_id=pair.d, other_transaction_id=same_side))["code"] == "wrong_direction"
    other_amount = add_txn(db, pair.cur, "credit", 250001, "2026-03-11")
    assert error(post(client, "", transaction_id=pair.d, other_transaction_id=other_amount))["code"] == "amount_mismatch"
    same_account = add_txn(db, pair.sav, "credit", 250000, "2026-03-11")
    assert error(post(client, "", transaction_id=pair.d, other_transaction_id=same_account))["code"] == "same_account"
    assert error(post(client, "", transaction_id=pair.d, account_id=pair.sav))["code"] == "same_account"
    assert count(db, "transfer_link") == 0


def test_a_row_in_a_suggested_link_must_be_decided_first(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    suggested(db, pair)
    cash = add_account(db, "cash", "Test Wallet", None)
    r = post(client, "", transaction_id=pair.d, account_id=cash)
    assert r.status_code == 409 and error(r)["code"] == "already_linked" and "suggested" in error(r)["message"]
    assert count(db, "transfer_link") == 1


def test_a_row_in_a_confirmed_link_must_be_unlinked_first(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    suggested(db, pair, "confirmed")
    other = add_txn(db, pair.cur, "credit", 250000, "2026-03-12")
    r = post(client, "", transaction_id=other, other_transaction_id=pair.d)
    assert r.status_code == 409 and error(r)["code"] == "already_linked" and "Unlink" in error(r)["message"]


def test_a_rejected_link_does_not_block_a_manual_one(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    suggested(db, pair, "rejected")
    assert post(client, "", transaction_id=pair.d, other_transaction_id=pair.c).status_code == 201


def test_unknown_fields_are_refused(client: TestClient, pair: Pair) -> None:
    r = client.post("/api/transfers", json={"transaction_id": pair.d, "account_id": pair.cur, "status": "suggested"})
    assert r.status_code == 422


def test_the_transactions_list_shows_each_rows_live_link(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    free = add_txn(db, pair.sav, "debit", 111, "2026-03-01")
    rejected = add_txn(db, pair.sav, "debit", 222, "2026-03-02")
    rc = add_txn(db, pair.cur, "credit", 222, "2026-03-02")
    add_link(db, pair.sav, pair.cur, 222, rejected, rc, "rejected")
    link = suggested(db, pair, "confirmed")
    rows = {t["id"]: t for t in client.get("/api/transactions").json()["items"]}
    assert (rows[pair.d]["transfer_link_id"], rows[pair.d]["transfer_status"]) == (link, "confirmed")
    assert (rows[pair.c]["transfer_link_id"], rows[pair.c]["transfer_status"]) == (link, "confirmed")
    assert rows[free]["transfer_link_id"] is None and rows[free]["transfer_status"] is None
    assert rows[rejected]["transfer_status"] is None  # a rejected pair does not hold the row


def test_the_transactions_list_gives_a_linked_rows_score(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    free = add_txn(db, pair.sav, "debit", 111, "2026-03-01")
    suggested(db, pair)
    rows = {t["id"]: t for t in client.get("/api/transactions").json()["items"]}
    assert rows[pair.d]["transfer_score"] == 80 and rows[pair.c]["transfer_score"] == 80
    assert rows[free]["transfer_score"] is None


def test_a_category_change_keeps_the_rows_link_marking(client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair)
    r = client.patch(f"/api/transactions/{pair.d}", json={"category_key": "cash_withdrawal"})
    assert r.status_code == 200 and r.json()["transfer_link_id"] == link and r.json()["transfer_status"] == "suggested"


# Possible misses: near-miss pairs the user is asked about once.
class Miss:
    """A debit and a credit that fit every rule but have no evidence of being the user's own money."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self.sav = add_account(db)
        self.cur = add_account(db, "current", "Test Current", "indian_bank")
        self.d = add_txn(db, self.sav, "debit", 1_200_000, "2026-09-08", narration=STRANGER)
        self.c = add_txn(db, self.cur, "credit", 1_200_000, "2026-09-08", narration=STRANGER)


def misses(client: TestClient) -> dict[str, Any]:
    r = client.get("/api/transfers/possible-misses")
    assert r.status_code == 200, r.text
    return r.json()


def answer(client: TestClient, miss: Miss, how: str) -> Any:
    return client.post("/api/transfers/possible-misses/answer",
                       json={"debit_transaction_id": miss.d, "credit_transaction_id": miss.c, "answer": how})


def test_the_possible_misses_routes_need_a_session(anon: TestClient) -> None:
    assert anon.get("/api/transfers/possible-misses").status_code == 401
    assert anon.post("/api/transfers/possible-misses/answer", json={}).status_code == 401


def test_no_pairs_means_an_empty_list(client: TestClient) -> None:
    assert misses(client) == {"items": [], "answered": 0, "size": 50}


def test_a_pair_is_listed_with_both_sides(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    page = misses(client)
    [item] = page["items"]
    assert (item["debit"]["account_name"], item["credit"]["account_name"]) == ("Test Savings", "Test Current")
    assert (item["debit"]["transaction"]["id"], item["credit"]["transaction"]["id"]) == (m.d, m.c)
    assert item["days_apart"] == 0 and page["answered"] == 0
    assert item["score"] == 60  # the amount, the day and the channel; no evidence of the user's own money


def test_yes_links_the_pair_by_hand_and_it_leaves_the_list(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    r = answer(client, m, "yes")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answered"] == 1 and body["link"]["status"] == "confirmed" and body["link"]["source"] == "manual"
    assert misses(client)["items"] == [] and misses(client)["answered"] == 1


def test_no_links_nothing_and_the_pair_never_comes_back(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    r = answer(client, m, "no")
    assert r.status_code == 200 and r.json() == {"link": None, "answered": 1}
    assert count(db, "transfer_link") == 0
    assert misses(client)["items"] == []
    client.post("/api/transfers/match")
    assert count(db, "transfer_link") == 0 and misses(client)["items"] == []


def test_a_second_answer_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    assert answer(client, m, "no").status_code == 200
    r = answer(client, m, "yes")
    assert r.status_code == 409 and error(r)["code"] == "already_answered"
    assert count(db, "transfer_link") == 0


def test_a_pair_that_is_not_a_near_miss_is_refused(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    r = client.post("/api/transfers/possible-misses/answer",
                    json={"debit_transaction_id": m.c, "credit_transaction_id": m.d, "answer": "yes"})
    assert r.status_code == 404 and error(r)["code"] == "not_a_near_miss"


def test_skip_is_not_an_answer(client: TestClient, db: sqlite3.Connection) -> None:
    m = Miss(db)
    assert answer(client, m, "skip").status_code == 422
    assert len(misses(client)["items"]) == 1 and misses(client)["answered"] == 0

def category(db: sqlite3.Connection, txn_id: int) -> tuple[str | None, str]:
    t = txn_repo.get_transaction(db, txn_id)
    assert t is not None
    return t.category_key, t.category_source


def test_confirming_puts_both_rows_in_self_transfer_and_unlinking_gives_them_back_to_the_rules(
        client: TestClient, db: sqlite3.Connection, pair: Pair) -> None:
    link = suggested(db, pair)
    assert post(client, f"/{link}/confirm").status_code == 200
    assert category(db, pair.d) == ("self_transfer", "rule") and category(db, pair.c) == ("self_transfer", "rule")
    assert post(client, f"/{link}/unlink").status_code == 200
    assert category(db, pair.d)[0] != "self_transfer" and category(db, pair.c) == (None, "none")


def test_a_category_the_user_chose_survives_confirming_and_unlinking(client: TestClient, db: sqlite3.Connection,
                                                                    pair: Pair) -> None:
    txn_repo.set_manual_category(db, pair.d, "cash_deposit")
    link = suggested(db, pair)
    post(client, f"/{link}/confirm")
    assert category(db, pair.d) == ("cash_deposit", "manual") and category(db, pair.c) == ("self_transfer", "rule")
    post(client, f"/{link}/unlink")
    assert category(db, pair.d) == ("cash_deposit", "manual")


def test_a_link_made_by_hand_categorises_both_rows_and_removing_it_gives_them_back(client: TestClient,
                                                                                  db: sqlite3.Connection,
                                                                                  pair: Pair) -> None:
    r = post(client, "", transaction_id=pair.d, other_transaction_id=pair.c)
    assert r.status_code == 201, r.text
    assert category(db, pair.d) == ("self_transfer", "rule") and category(db, pair.c) == ("self_transfer", "rule")
    assert post(client, f"/{r.json()['id']}/unlink").status_code == 200
    assert category(db, pair.c) == (None, "none")


def test_a_row_linked_to_an_account_with_no_statement_is_categorised_too(client: TestClient, db: sqlite3.Connection,
                                                                        pair: Pair) -> None:
    cash = add_account(db, "cash", "Test Cash", None)
    r = post(client, "", transaction_id=pair.d, account_id=cash)
    assert r.status_code == 201, r.text
    assert category(db, pair.d) == ("self_transfer", "rule")

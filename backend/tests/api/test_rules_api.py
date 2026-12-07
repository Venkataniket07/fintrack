"""/api/rules: rulesets, drafts, previews, applies, undo and resume over HTTP. All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.api import rules as api
from app.repo import rules as repo
from app.services import rules as svc
from tests.repo.rules_support import B, categories_of, ledger, rs, table


@pytest.fixture
def world(db: sqlite3.Connection, tmp_path: Path) -> list[int]:
    return ledger(db, tmp_path)


def draft_b(client: TestClient) -> dict[str, Any]:
    d = client.post("/api/rules/drafts", json={}).json()
    r = client.put(f"/api/rules/{d['id']}", json={"ruleset": rs(B).model_dump(mode="json"), "expected_revision": d["revision"],
                                                  "note": "more places"})
    assert r.status_code == 200, r.text
    return r.json()


def preview(client: TestClient, draft: int) -> dict[str, Any]:
    r = client.post(f"/api/rules/{draft}/dry-run")
    assert r.status_code == 200, r.text
    return r.json()


def detail(r: Any) -> dict[str, Any]:
    return r.json()["detail"]


# access


def test_every_route_needs_a_session(anon: TestClient) -> None:
    for method, path in (("get", "/api/rules"), ("get", "/api/rules/1"), ("get", "/api/rules/runs"), ("post", "/api/rules/drafts"),
                         ("put", "/api/rules/1"), ("delete", "/api/rules/1"), ("post", "/api/rules/1/activate"),
                         ("post", "/api/rules/1/dry-run"), ("post", "/api/rules/apply"), ("get", "/api/rules/runs/1"),
                         ("post", "/api/rules/runs/1/undo"), ("post", "/api/rules/runs/1/resume"),
                         ("post", "/api/rules/runs/1/cancel"), ("get", "/api/rules/runs/1/changes"),
                         ("get", "/api/rules/runs/1/conflicts")):
        assert getattr(anon, method)(path).status_code == 401, (method, path)


def test_every_code_a_service_can_raise_has_a_status() -> None:
    assert set(api._STATUS) == set(svc.CODES)


# reading


def test_an_empty_database_has_no_rulesets(client: TestClient) -> None:
    body = client.get("/api/rules").json()
    assert body == {"active": None, "applied_id": None, "in_sync": False, "run": None, "rulesets": []}
    assert client.get("/api/rules/runs").json() == {"items": []}


def test_the_list_says_what_is_active_and_whether_the_rows_are_on_it(client: TestClient, world: list[int]) -> None:
    body = client.get("/api/rules").json()
    assert body["active"]["version"] == 1 and body["active"]["state"] == "active" and body["applied_id"] is None
    assert [r["version"] for r in body["rulesets"]] == [1] and not body["in_sync"] and body["run"] is None


def test_one_ruleset_comes_with_its_content(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    r = client.get("/api/rules/1")
    assert r.status_code == 200
    body = r.json()
    assert body["info"]["version"] == 1 and body["ruleset"] == repo.load(db, 1).model_dump(mode="json")
    missing = client.get("/api/rules/99")
    assert missing.status_code == 404 and detail(missing)["code"] == "not_found"


# drafts


def test_a_draft_is_made_edited_and_discarded(client: TestClient, world: list[int]) -> None:
    r = client.post("/api/rules/drafts", json={"note": "try more places"})
    assert r.status_code == 201
    d = r.json()
    assert (d["state"], d["parent_version"], d["note"], d["revision"]) == ("draft", 1, "try more places", 1)
    edited = client.put(f"/api/rules/{d['id']}", json={"ruleset": rs(B).model_dump(mode="json"),
                                                       "expected_revision": d["revision"]}).json()
    assert edited["revision"] == 2 and edited["checksum"] == rs(B).checksum()
    assert client.get(f"/api/rules/{edited['id']}").json()["ruleset"] == rs(B).model_dump(mode="json")
    assert client.delete(f"/api/rules/{edited['id']}").status_code == 204
    assert client.get(f"/api/rules/{edited['id']}").status_code == 404


def test_a_saved_rule_reads_back_and_saves_again_with_the_same_conditions(client: TestClient, world: list[int]) -> None:
    def word(v: str) -> dict[str, Any]:
        return {"op": "contains_word", "field": "subject", "value": v}

    both = {"op": "all", "items": [word("uber"), word("ola")]}
    shapes = [
        both,
        {"op": "all", "items": [{"op": "equals", "field": "direction", "value": "debit"}, word("uber"), word("ola")]},
        {"op": "any", "items": [both, word("rapido")]},
        {"op": "not", "item": both},
        {"op": "any", "items": [word("uber"), word("ola")]},
    ]
    d = client.post("/api/rules/drafts", json={}).json()
    base = rs(B).model_dump(mode="json")
    revision = d["revision"]
    for when in shapes:
        body = {**base, "rules": [{**base["rules"][0], "when": when}]}
        saved = client.put(f"/api/rules/{d['id']}", json={"ruleset": body, "expected_revision": revision})
        assert saved.status_code == 200, saved.text
        revision = saved.json()["revision"]
        first = client.get(f"/api/rules/{d['id']}").json()["ruleset"]
        assert first["rules"][0]["when"] == when
        again = client.put(f"/api/rules/{d['id']}", json={"ruleset": first, "expected_revision": revision})
        revision = again.json()["revision"]
        assert client.get(f"/api/rules/{d['id']}").json()["ruleset"] == first
        assert again.json()["checksum"] == saved.json()["checksum"]


def test_an_edit_from_an_old_revision_is_a_conflict(client: TestClient, world: list[int]) -> None:
    d = client.post("/api/rules/drafts", json={}).json()
    body = {"ruleset": rs(B).model_dump(mode="json"), "expected_revision": d["revision"]}
    assert client.put(f"/api/rules/{d['id']}", json=body).status_code == 200
    r = client.put(f"/api/rules/{d['id']}", json=body)
    assert r.status_code == 409 and detail(r)["code"] == "stale_ruleset"


def test_a_ruleset_that_does_not_fit_is_422_and_is_not_echoed(client: TestClient, world: list[int]) -> None:
    d = client.post("/api/rules/drafts", json={}).json()
    bad = rs(B).model_dump(mode="json")
    bad["rules"][0]["category"] = "secret_unknown_key"
    r = client.put(f"/api/rules/{d['id']}", json={"ruleset": bad, "expected_revision": 1})
    assert r.status_code == 422 and detail(r)["code"] == "invalid_ruleset" and "secret_unknown_key" in detail(r)["message"]
    r = client.put(f"/api/rules/{d['id']}", json={"ruleset": {"categories": []}, "expected_revision": 1})
    assert r.status_code == 422 and detail(r)["code"] == "invalid_ruleset"
    assert client.get(f"/api/rules/{d['id']}").json()["info"]["revision"] == 1


def test_an_active_ruleset_is_not_edited_or_discarded_and_nothing_is_copied_from_nothing(client: TestClient, world: list[int]) -> None:
    for r in (client.put("/api/rules/1", json={"ruleset": rs(B).model_dump(mode="json"), "expected_revision": 1}),
              client.delete("/api/rules/1"), client.post("/api/rules/1/activate")):
        assert r.status_code == 409 and detail(r)["code"] == "not_a_draft"
    assert client.post("/api/rules/drafts", json={"from_id": 99}).status_code == 404


def test_a_second_draft_is_refused_while_one_is_open(client: TestClient, world: list[int]) -> None:
    first = client.post("/api/rules/drafts", json={}).json()
    r = client.post("/api/rules/drafts", json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "draft_exists"
    assert [i["id"] for i in client.get("/api/rules").json()["rulesets"] if i["state"] == "draft"] == [first["id"]]


def test_a_draft_needs_an_active_ruleset_to_copy(client: TestClient) -> None:
    r = client.post("/api/rules/drafts", json={})
    assert r.status_code == 409 and detail(r)["code"] == "no_active_ruleset"


def test_activation_changes_what_is_active_and_not_the_rows(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    d = draft_b(client)
    before = table(db)
    r = client.post(f"/api/rules/{d['id']}/activate")
    assert r.status_code == 200 and r.json()["info"]["state"] == "active" and r.json()["unknown_key_rows"] == 0
    body = client.get("/api/rules").json()
    assert body["active"]["id"] == d["id"] and not body["in_sync"]
    assert table(db) == before


# preview


def test_a_preview_says_what_would_change_and_changes_nothing(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    d = draft_b(client)
    before = table(db)
    p = preview(client, d["id"])
    assert (p["changed"], p["aggregate_only"], p["skipped_manual"]) == (12, False, 0)
    assert sorted((m["from_key"], m["to_key"], m["rows"]) for m in p["moves"]) == [
        ("none", "food", 4), ("none", "shopping", 4), ("none", "transport", 4)]
    assert p["run"]["kind"] == "dry_run" and p["run"]["state"] == "completed" and p["run"]["expires_at"]
    assert table(db) == before


def test_the_proposals_of_a_preview_are_paged_and_name_keys_only(client: TestClient, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    page = client.get(f"/api/rules/runs/{p['run']['id']}/changes", params={"limit": 5}).json()
    assert len(page["items"]) == 5 and page["next_after"] == page["items"][-1]["txn_id"]
    assert set(page["items"][0]) == {"txn_id", "before_key", "before_source", "after_key", "after_source", "rule_id", "rule", "via"}
    rest = client.get(f"/api/rules/runs/{p['run']['id']}/changes", params={"after": page["next_after"], "limit": 100}).json()
    assert len(rest["items"]) == 7 and rest["next_after"] is None
    assert client.get("/api/rules/runs/999/changes").status_code == 404
    assert client.get(f"/api/rules/runs/{p['run']['id']}/changes", params={"limit": 0}).status_code == 422
    assert client.get(f"/api/rules/runs/{p['run']['id']}/changes", params={"limit": 5000}).status_code == 422


def test_a_change_names_the_rule_that_decided_it(client: TestClient, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    items = client.get(f"/api/rules/runs/{p['run']['id']}/changes").json()["items"]
    assert {(i["after_key"], i["rule"]) for i in items} == {("food", "food"), ("shopping", "shopping"), ("transport", "transport")}
    assert all(i["via"] == "rule" and i["rule_id"] is not None for i in items)


def test_only_a_draft_is_previewed(client: TestClient, world: list[int]) -> None:
    r = client.post("/api/rules/1/dry-run")
    assert r.status_code == 409 and detail(r)["code"] == "not_a_draft"
    assert client.post("/api/rules/99/dry-run").status_code == 404


def test_run_the_rules_in_use_and_undo_with_a_draft_open(
        client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    version = draft_b(client)["id"]
    assert client.post(f"/api/rules/{version}/activate").status_code == 200
    assert client.post("/api/rules/drafts", json={}).status_code == 201
    db.execute("""UPDATE "transaction" SET category_key = 'shopping', category_source = 'manual' WHERE id = ?""",
               (world[1],))
    start = table(db)
    before = client.get("/api/rules").json()

    response = client.post(f"/api/rules/{version}/dry-run", params={"scope": "active"})
    assert response.status_code == 200, response.text
    p = response.json()
    assert (p["changed"], p["skipped_manual"]) == (11, 1)
    assert table(db) == start

    response = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]})
    assert response.status_code == 200, response.text
    applied = response.json()
    assert (applied["applied"], applied["skipped_manual"]) == (11, 1)
    assert categories_of(db)[world[1]] == ("shopping", "manual")
    now = client.get("/api/rules").json()
    assert now["in_sync"] and now["rulesets"] == before["rulesets"]

    response = client.post(f"/api/rules/runs/{applied['run']['id']}/undo")
    assert response.status_code == 200, response.text
    assert response.json()["applied"] == 11 and table(db) == start
    assert client.get("/api/rules").json() == before


def test_an_active_preview_cannot_be_applied_after_switching_versions(client: TestClient, world: list[int]) -> None:
    draft = draft_b(client)["id"]
    wrong = client.post(f"/api/rules/{draft}/dry-run", params={"scope": "active"})
    assert wrong.status_code == 409 and detail(wrong)["code"] == "ruleset_changed"
    response = client.post("/api/rules/1/dry-run", params={"scope": "active"})
    assert response.status_code == 200, response.text
    assert client.post(f"/api/rules/{draft}/activate").status_code == 200
    applied = client.post("/api/rules/apply", json={"dry_run_id": response.json()["run"]["id"]})
    assert applied.status_code == 409 and detail(applied)["code"] == "preview_stale"


def test_runs_are_listed_newest_first_and_read_one_by_one(client: TestClient, world: list[int]) -> None:
    d = draft_b(client)["id"]
    a, b = preview(client, d)["run"]["id"], preview(client, d)["run"]["id"]
    assert [r["id"] for r in client.get("/api/rules/runs").json()["items"]] == [b, a]
    assert [r["id"] for r in client.get("/api/rules/runs", params={"limit": 1}).json()["items"]] == [b]
    one = client.get(f"/api/rules/runs/{a}").json()
    assert one["id"] == a and one["kind"] == "dry_run" and one["summary"]["checksum"] == rs(B).checksum()
    assert client.get("/api/rules/runs/999").status_code == 404


# apply, undo, resume


def test_an_apply_moves_the_rows_and_says_how_many(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    r = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["applied"], out["stale"], out["skipped_manual"], out["new_rows"]) == (12, 0, 0, 0)
    assert out["run"]["kind"] == "apply" and out["run"]["state"] == "completed" and out["run"]["dry_run_id"] == p["run"]["id"]
    now = client.get("/api/rules").json()
    assert now["in_sync"] and now["run"] is None
    assert [k for k, _ in categories_of(db).values()].count("transport") == 4


@pytest.mark.parametrize("scope", ["draft", "active"])
def test_with_the_jobs_flag_an_apply_answers_at_once_with_the_run_still_running_and_a_job_finishes_it(
        client: TestClient, db: sqlite3.Connection, world: list[int], monkeypatch: pytest.MonkeyPatch,
        scope: str) -> None:
    from datetime import UTC, datetime, timedelta

    from app import config
    from app.services import jobs as svc_jobs
    from app.services import rules_apply
    from app.services.jobs import ManualClock, Runtime
    monkeypatch.setattr(config, "JOBS_RULES_APPLY", "jobs")
    version = draft_b(client)["id"]
    if scope == "active":
        assert client.post(f"/api/rules/{version}/activate").status_code == 200
    p = client.post(f"/api/rules/{version}/dry-run", params={"scope": scope})
    assert p.status_code == 200, p.text
    r = client.post("/api/rules/apply", json={"dry_run_id": p.json()["run"]["id"]})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["run"]["state"] == "running" and out["applied"] == 0
    assert [k for k, _ in categories_of(db).values()].count("transport") == 0
    assert client.get("/api/rules").json()["run"]["id"] == out["run"]["id"]  # the page can poll it
    rt = Runtime(handlers={rules_apply.JOB_TYPE: svc_jobs.HANDLERS[rules_apply.JOB_TYPE]},
                 clock=ManualClock(datetime.now(UTC) + timedelta(minutes=1)))
    assert rt.run_one(db) is not None
    done = client.get(f"/api/rules/runs/{out['run']['id']}").json()
    assert done["state"] == "completed" and done["rows_changed"] == 12
    assert [k for k, _ in categories_of(db).values()].count("transport") == 4


def test_a_preview_that_no_longer_fits_is_refused_with_its_own_status(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    d = draft_b(client)["id"]
    p = preview(client, d)
    db.execute("UPDATE ruleset SET revision = revision + 1 WHERE id = ?", (d,))
    r = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]})
    assert r.status_code == 409 and detail(r)["code"] == "preview_stale"
    db.execute("UPDATE ruleset SET revision = revision - 1 WHERE id = ?", (d,))
    db.execute("UPDATE rule_run SET expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?", (p["run"]["id"],))
    r = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]})
    assert r.status_code == 410 and detail(r)["code"] == "preview_expired"
    assert client.post("/api/rules/apply", json={"dry_run_id": 999}).status_code == 409
    assert client.post("/api/rules/apply", json={}).status_code == 422


def test_a_run_that_fails_says_so_and_is_resumed_over_http(client: TestClient, db: sqlite3.Connection, world: list[int],
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    db.execute("INSERT INTO app_setting (key, value) VALUES ('rules_apply_chunk', 4)")
    p = preview(client, draft_b(client)["id"])
    real = repo.record_chunk
    calls = {"n": 0}

    def break_second(*a: Any, **kw: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("UPI-ZOMATO secret narration")
        return real(*a, **kw)

    monkeypatch.setattr(repo, "record_chunk", break_second)
    r = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]})
    assert r.status_code == 500 and detail(r)["code"] == "run_failed" and "secret" not in r.text and "ZOMATO" not in r.text
    monkeypatch.setattr(repo, "record_chunk", real)
    run = client.get("/api/rules/runs").json()["items"][0]
    assert run["state"] == "failed" and run["error"] == "RuntimeError" and run["rows_seen"] == 4
    assert client.get("/api/rules").json()["run"] is None
    done = client.post(f"/api/rules/runs/{run['id']}/resume")
    assert done.status_code == 200 and done.json()["run"]["state"] == "completed" and done.json()["applied"] == 12
    assert client.post(f"/api/rules/runs/{run['id']}/resume").status_code == 409


def test_an_undo_gives_the_rows_back_and_lists_what_it_left(client: TestClient, db: sqlite3.Connection, world: list[int]) -> None:
    start = table(db)
    p = preview(client, draft_b(client)["id"])
    applied = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]}).json()["run"]["id"]
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (world[1],))
    r = client.post(f"/api/rules/runs/{applied}/undo", json={"reactivate": True})
    assert r.status_code == 200, r.text
    u = r.json()
    assert (u["applied"], u["stale"]) == (11, 1) and u["run"]["kind"] == "undo" and u["run"]["undoes_run_id"] == applied
    assert client.get(f"/api/rules/runs/{u['run']['id']}/conflicts").json() == {"items": [world[1]]}
    assert client.get(f"/api/rules/runs/{applied}").json()["state"] == "partially_undone"
    now = {i: s for i, s in categories_of(db).items()}
    assert now[world[1]] == ("rent", "manual")
    assert [r for r in table(db) if r[0] != world[1]] == [r for r in start if r[0] != world[1]]
    assert client.get("/api/rules").json()["active"]["version"] == 1
    again = client.post(f"/api/rules/runs/{applied}/undo", json={})
    assert again.status_code == 409 and detail(again)["code"] == "already_undone"


def test_an_undo_with_no_body_puts_the_rules_back_too(client: TestClient, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    applied = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]}).json()["run"]["id"]
    assert client.post(f"/api/rules/runs/{applied}/undo").status_code == 200
    assert client.get("/api/rules").json()["active"]["version"] == 1


def test_a_cancel_stops_a_run_and_a_finished_one_cannot_be_cancelled(client: TestClient, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    applied = client.post("/api/rules/apply", json={"dry_run_id": p["run"]["id"]}).json()["run"]["id"]
    r = client.post(f"/api/rules/runs/{applied}/cancel")
    assert r.status_code == 409 and detail(r)["code"] == "bad_run_state"
    missing = client.post("/api/rules/runs/999/cancel")
    assert missing.status_code == 404 and detail(missing)["code"] == "not_found"


def test_conflicts_are_only_for_an_undo(client: TestClient, world: list[int]) -> None:
    p = preview(client, draft_b(client)["id"])
    r = client.get(f"/api/rules/runs/{p['run']['id']}/conflicts")
    assert r.status_code == 409 and detail(r)["code"] == "bad_run_state"

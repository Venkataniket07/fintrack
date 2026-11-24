"""A rules run that a stop of the app left `running` is marked failed when the app starts, so it can be resumed and
does not hold the slot for ever. All data is invented."""

import sqlite3

from fastapi.testclient import TestClient

from app.main import app
from app.repo import rules
from app.rules.ruleset import RuleSet

ONE = RuleSet.model_validate({
    "categories": [{"key": "food", "label": "Food", "kind": "expense"}],
    "rules": [{"ref": "food", "priority": 10, "category": "food",
               "when": {"op": "contains_word", "field": "subject", "value": "swiggy"}}]})


def test_a_run_left_running_is_failed_at_startup_and_frees_the_slot(db: sqlite3.Connection) -> None:
    rs = rules.create_draft(db, ONE, source="user")
    rules.activate(db, rs.id)
    run = rules.create_run(db, "apply", rs.id, from_ruleset_id=rs.id)
    rules.transition(db, run, "running")
    assert rules.active_run(db) is not None
    with TestClient(app):  # the lifespan runs the startup steps
        pass
    after = rules.get_run(db, run)
    assert after is not None and after.state == "failed" and after.error is not None
    assert rules.active_run(db) is None
    assert rules.transition(db, run, "running").state == "running"  # and it can be resumed

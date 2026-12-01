"""W1: public badge and report. Off by default, tests only, nothing that leaks a weakness."""

import uuid

from app.db.models.accounts import Repo, User
from app.db.models.runs import Run
from tests.conftest import bearer
from tests.test_results import post, run, t  # noqa: F401  (run is a fixture)


def owner_headers(db, make_token):
    owner = db.query(User).one()
    return bearer(make_token(user_id=owner.id, login=owner.github_login, github_id=str(owner.github_id)))


def switch(client, db, make_token, on=True):
    repo = db.query(Repo).one()
    return client.patch(
        f"/v1/repos/{repo.id}", json={"public_report": on}, headers=owner_headers(db, make_token)
    )


def finish(db, run_started, ref="refs/heads/main"):
    row = db.get(Run, uuid.UUID(run_started.id))
    row.status, row.ref = "completed", ref
    db.commit()


def test_everything_is_off_by_default_and_unknown_looks_the_same(client, run, db):
    off = client.get("/badge/alice/demo.svg")
    unknown = client.get("/badge/nobody/nothing.svg")
    assert off.status_code == unknown.status_code == 200
    assert "not enabled" in off.text and "not enabled" in unknown.text
    assert client.get("/public/alice/demo").status_code == 404
    assert client.get("/public/nobody/nothing").status_code == 404


def test_the_owner_switches_it_on_and_off(client, run, db, make_token):
    assert switch(client, db, make_token).json()["public_report"] is True
    assert "not enabled" not in client.get("/badge/alice/demo.svg").text
    assert client.get("/public/alice/demo").status_code == 200
    assert switch(client, db, make_token, on=False).json()["public_report"] is False
    assert client.get("/public/alice/demo").status_code == 404


def test_names_are_matched_without_regard_to_case(client, run, db, make_token):
    switch(client, db, make_token)
    assert client.get("/public/ALICE/Demo").status_code == 200


def test_badge_shows_needs_attention_when_a_test_catches_a_change(client, run, db, make_token):
    switch(client, db, make_token)
    post(client, run, [t("test_zero", "passed", "failed", 0, 3, "DID NOT RAISE ValueError")])
    finish(db, run)
    assert "needs attention" in client.get("/badge/alice/demo.svg").text


def test_badge_shows_passing_when_nothing_is_caught(client, run, db, make_token):
    switch(client, db, make_token)
    post(client, run, [t("test_ok", "passed", "passed")])
    finish(db, run)
    assert "passing" in client.get("/badge/alice/demo.svg").text


def test_a_pull_request_run_does_not_set_the_badge(client, run, db, make_token):
    switch(client, db, make_token)
    post(client, run, [t("test_zero", "passed", "failed", 0, 3, "boom")])
    finish(db, run, ref="refs/pull/7/merge")
    assert "no runs yet" in client.get("/badge/alice/demo.svg").text


def test_the_public_page_never_shows_findings_test_code_or_failure_text(client, run, db, make_token):
    switch(client, db, make_token)
    post(client, run, [t("test_zero", "passed", "failed", 0, 3, "DID NOT RAISE ValueError")])
    finish(db, run)
    response = client.get("/public/alice/demo")
    body = response.text
    for forbidden in ("DID NOT RAISE", "def test_x", "test_zero", "finding", str(run.id)):
        assert forbidden not in body
    data = response.json()
    assert data["runs"][0]["counts"]["catches"] == 1
    assert set(data["runs"][0]) == {"sha", "event", "status", "state", "started_at", "counts"}


def test_switching_needs_sign_in_and_ownership(client, run, db, make_token):
    repo = db.query(Repo).one()
    assert client.patch(f"/v1/repos/{repo.id}", json={"public_report": True}).status_code == 401
    stranger = bearer(make_token(user_id=uuid.uuid4(), login="mallory", github_id="999"))
    assert client.get("/v1/me", headers=stranger).status_code == 200
    assert client.patch(f"/v1/repos/{repo.id}", json={"public_report": True}, headers=stranger).status_code == 404
    assert client.get("/public/alice/demo").status_code == 404

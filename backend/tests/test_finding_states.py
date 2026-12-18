"""W2: the life of a finding (open, fixed, dismissed), settings, and skip rules."""
from app.db.models.accounts import Repo
from app.db.models.findings import FindingState
from app.db.models.runs import Run
from app.services import repo_settings
from tests.conftest import bearer
from tests.test_findings import finding, finish, scanner, send
from tests.test_results import run  # noqa: F401  (run is a fixture)
from tests.test_run_view import owner_headers


def states(db):
    db.expire_all()
    return {s.rule_id: s for s in db.query(FindingState).all()}


def as_push_to_main(db, run, sha="a" * 40):
    row = db.get(Run, __import__("uuid").UUID(str(run.id)))
    row.event, row.ref, row.sha = "push", "refs/heads/main", sha
    repo = db.get(Repo, row.repo_id)
    repo.default_branch = "main"
    db.commit()


def repo_id(db):
    return db.query(Repo).one().id


# ------------------------------------------------------------------ lifecycle

def test_a_reported_finding_becomes_an_open_state(client, run, db):
    send(client, run, [finding()])
    assert states(db)["B602"].state == "open"


def test_a_pull_request_run_never_marks_fixed(client, run, db):
    row = db.get(Run, __import__("uuid").UUID(str(run.id)))
    row.event, row.ref = "pull_request", "refs/pull/1/merge"
    db.commit()
    send(client, run, [finding()])
    send(client, run, [])  # same (PR) run reports nothing now
    assert states(db)["B602"].state == "open"


def test_a_default_branch_push_marks_fixed_when_gone_and_scanner_ran(client, run, db):
    send(client, run, [finding()])
    as_push_to_main(db, run)
    send(client, run, [])
    assert states(db)["B602"].state == "fixed"
    assert states(db)["B602"].fixed_sha == "a" * 40


def test_not_fixed_when_the_scanner_did_not_run(client, run, db):
    send(client, run, [finding()])
    as_push_to_main(db, run)
    send(client, run, [], scanners=[scanner(status="failed", reason="boom")])
    assert states(db)["B602"].state == "open"


def test_not_fixed_when_findings_were_left_out(client, run, db):
    send(client, run, [finding()])
    as_push_to_main(db, run)
    send(client, run, [], omitted=3)
    assert states(db)["B602"].state == "open"


def test_a_fixed_finding_that_returns_reopens(client, run, db):
    send(client, run, [finding()])
    as_push_to_main(db, run)
    send(client, run, [])
    send(client, run, [finding()])
    assert states(db)["B602"].state == "open"
    assert states(db)["B602"].fixed_sha is None


# ------------------------------------------------------------------ dismissing

def patch(client, db, make_token, state_id, body):
    return client.patch(f"/v1/findings/{state_id}", json=body, headers=owner_headers(db, make_token))


def test_dismissing_needs_a_reason_and_hides_it_from_the_comment(client, run, db, make_token):
    send(client, run, [finding()])
    sid = str(states(db)["B602"].id)
    assert patch(client, db, make_token, sid, {"state": "dismissed"}).status_code == 422
    ok = patch(client, db, make_token, sid, {"state": "dismissed", "reason": "false_alarm", "note": "test data"})
    assert ok.status_code == 200 and ok.json()["state"] == "dismissed"

    comment = finish(client, run)
    assert "subprocess call" not in comment
    assert "1 finding(s) you dismissed" in comment

    view = client.get(f"/v1/runs/{run.id}/findings", headers=owner_headers(db, make_token)).json()
    assert view["findings"] == [] and view["counts"]["dismissed"] == 1


def test_a_dismissed_finding_stays_dismissed_when_seen_again(client, run, db, make_token):
    send(client, run, [finding()])
    sid = str(states(db)["B602"].id)
    patch(client, db, make_token, sid, {"state": "dismissed", "reason": "other"})
    send(client, run, [finding()])
    assert states(db)["B602"].state == "dismissed"


def test_reopening_clears_the_reason(client, run, db, make_token):
    send(client, run, [finding()])
    sid = str(states(db)["B602"].id)
    patch(client, db, make_token, sid, {"state": "dismissed", "reason": "accepted_risk"})
    back = patch(client, db, make_token, sid, {"state": "open"}).json()
    assert back["state"] == "open" and back["dismiss_reason"] is None


def test_the_findings_list_filters_by_state_and_counts(client, run, db, make_token):
    send(client, run, [finding(), finding(rule="B105", line=9)])
    sid = str(states(db)["B105"].id)
    patch(client, db, make_token, sid, {"state": "dismissed", "reason": "false_alarm"})
    url = f"/v1/repos/{repo_id(db)}/findings"
    openn = client.get(url, headers=owner_headers(db, make_token)).json()
    assert openn["counts"] == {"open": 1, "fixed": 0, "dismissed": 1}
    assert [f["rule_id"] for f in openn["findings"]] == ["B602"]
    dis = client.get(url + "?state=dismissed", headers=owner_headers(db, make_token)).json()
    assert [f["rule_id"] for f in dis["findings"]] == ["B105"]


def test_only_the_owner_can_read_or_change_findings(client, run, db, make_token):
    send(client, run, [finding()])
    sid = str(states(db)["B602"].id)
    assert client.get(f"/v1/repos/{repo_id(db)}/findings").status_code in (401, 403)
    assert client.patch(f"/v1/findings/{sid}", json={"state": "open"}).status_code in (401, 403)
    other = make_token(user_id="11111111-1111-1111-1111-111111111111", login="x", github_id="999")
    assert client.patch(f"/v1/findings/{sid}", json={"state": "open"}, headers=bearer(other)).status_code == 404


# ------------------------------------------------------------------ settings

def test_settings_default_save_and_validate(client, run, db, make_token):
    url = f"/v1/repos/{repo_id(db)}/settings"
    h = owner_headers(db, make_token)
    assert client.get(url, headers=h).json() == {
        "ignored_paths": [], "run_on": "both", "skip_drafts": False, "public_report": False}
    new = {"ignored_paths": [" docs/ ", "*.md", "docs/"], "run_on": "push", "skip_drafts": True,
           "public_report": True}
    saved = client.put(url, json=new, headers=h)
    assert saved.status_code == 200
    assert saved.json()["ignored_paths"] == ["docs/", "*.md"]
    db.expire_all()
    assert db.query(Repo).one().public_report is True
    assert client.put(url, json={"ignored_paths": ["../x"]}, headers=h).status_code == 422
    assert client.put(url, json={"run_on": "never"}, headers=h).status_code == 422


def test_usage_view(client, run, db, make_token):
    r = client.get(f"/v1/repos/{repo_id(db)}/usage", headers=owner_headers(db, make_token))
    assert r.status_code == 200
    assert r.json()["tokens_today"]["repo"]["used"] == 0


def test_ignored_paths_matching():
    ig = repo_settings.is_ignored
    assert ig("docs/a/b.py", ["docs/"]) and ig("docs/a.py", ["docs"])
    assert ig("src/x.md", ["*.md"]) and ig("tests/test_a.py", ["tests/*.py"])
    assert not ig("src/docs_x.py", ["docs/"]) and not ig(None, ["docs/"]) and not ig("a.py", [])


def test_findings_in_ignored_paths_are_not_stored(client, run, db, make_token):
    h = owner_headers(db, make_token)
    client.put(f"/v1/repos/{repo_id(db)}/settings", json={"ignored_paths": ["vendor/"]}, headers=h)
    send(client, run, [finding(file="vendor/x.py"), finding(rule="B105", file="app.py")])
    assert set(states(db)) == {"B105"}


# ------------------------------------------------------------------ skip rules

def start(client, make_github_token, event="pull_request", **body):
    return client.post(
        "/v1/runs", json={"contract_version": 1, **body},
        headers=bearer(make_github_token(event_name=event, ref="refs/pull/1/merge")),
    )


def test_skip_rules(client, make_github_token, registered_repo, db, make_token):
    h = owner_headers(db, make_token)
    url = f"/v1/repos/{db.query(Repo).one().id}/settings"
    client.put(url, json={"run_on": "pull_request", "skip_drafts": True}, headers=h)

    pushed = start(client, make_github_token, event="push")
    assert pushed.json()["skipped"] is True and "pull requests only" in pushed.json()["reason"]
    drafted = start(client, make_github_token, draft=True)
    assert drafted.status_code == 200 and drafted.json()["skipped"] is True
    assert db.query(Run).count() == 0

    ok = start(client, make_github_token)
    assert ok.status_code in (200, 201) and "run_id" in ok.json()


def test_ignored_paths_drop_changed_functions_at_start(client, make_github_token, registered_repo, db, make_token):
    h = owner_headers(db, make_token)
    client.put(f"/v1/repos/{db.query(Repo).one().id}/settings", json={"ignored_paths": ["vendor/"]}, headers=h)
    funcs = [{"file": "vendor/a.py", "name": "f"}, {"file": "app.py", "name": "g"}]
    r = start(client, make_github_token, changed_functions=funcs)
    assert r.status_code in (200, 201)
    names = [f["name"] for f in db.query(Run).one().summary["changed_functions"]]
    assert names == ["g"]

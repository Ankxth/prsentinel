"""A repository's findings over time, and dismissing them (W2). Dashboard-facing, owner only.

  GET   /v1/repos/{id}/findings?state=open|fixed|dismissed|all   the repo-wide findings list
  PATCH /v1/findings/{state_id}                                  dismiss (with a reason) or reopen

Dismissing never deletes anything: the finding stays on the page under "dismissed" and can be
reopened. A dismissed finding is only counted in the PR comment and on the run page.
"""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.db.models.accounts import Repo, User
from app.db.models.findings import DISMISS_REASONS, Finding, FindingState
from app.db.models.runs import Run
from app.db.session import get_db
from app.services import repo_settings
from app.services.findings import SEVERITY_RANK, clean

router = APIRouter(tags=["finding states"])

MAX_LISTED = 500


def _own_repo(db: Session, user: User, repo_id: UUID) -> Repo:
    repo = db.scalar(select(Repo).where(Repo.id == repo_id, Repo.owner_user_id == user.id))
    if repo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    return repo


def _own_state(db: Session, user: User, state_id: UUID) -> FindingState:
    row = db.scalar(
        select(FindingState)
        .join(Repo, Repo.id == FindingState.repo_id)
        .where(FindingState.id == state_id, Repo.owner_user_id == user.id)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Finding not found.")
    return row


def _item(s: FindingState, latest: tuple[Finding, UUID] | None) -> dict:
    finding, run_id = latest if latest else (None, None)
    return {
        "id": str(s.id),
        "state": s.state,
        "tool": s.tool,
        "rule_id": s.rule_id,
        "severity": s.severity,
        "file": s.file,
        "line": s.line,
        "message": s.message,
        "dismiss_reason": s.dismiss_reason,
        "dismiss_note": s.dismiss_note,
        "first_seen_sha": s.first_seen_sha[:7],
        "last_seen_sha": s.last_seen_sha[:7],
        "last_seen_at": s.last_seen_at,
        "fixed_sha": s.fixed_sha[:7] if s.fixed_sha else None,
        "fixed_at": s.fixed_at,
        "run_id": str(run_id) if run_id else None,
        "triage": finding.triage if finding else None,
        "proof": finding.proof_status if finding else None,
    }


@router.get("/v1/repos/{repo_id}/findings")
def list_findings(
    repo_id: UUID,
    state: Literal["open", "fixed", "dismissed", "all"] = Query("open"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    repo = _own_repo(db, user, repo_id)
    ignored = repo_settings.get(repo)["ignored_paths"]
    rows = [
        s
        for s in db.scalars(select(FindingState).where(FindingState.repo_id == repo.id))
        if not repo_settings.is_ignored(s.file, ignored)
    ]
    counts = {"open": 0, "fixed": 0, "dismissed": 0}
    for s in rows:
        counts[s.state] = counts.get(s.state, 0) + 1

    wanted = [s for s in rows if state == "all" or s.state == state]
    wanted.sort(
        key=lambda s: (SEVERITY_RANK.get(s.severity, 3), -s.last_seen_at.timestamp(), s.file or "")
    )
    wanted = wanted[:MAX_LISTED]

    latest: dict[str, tuple[Finding, UUID]] = {}
    fps = [s.fingerprint for s in wanted]
    if fps:
        for finding, run_id in db.execute(
            select(Finding, Run.id)
            .join(Run, Run.id == Finding.run_id)
            .where(Run.repo_id == repo.id, Finding.fingerprint.in_(fps))
            .order_by(Run.started_at.asc())
        ):
            latest[finding.fingerprint] = (finding, run_id)  # the newest run wins
    return {
        "counts": counts,
        "findings": [_item(s, latest.get(s.fingerprint)) for s in wanted],
        "note": "A finding is a hint, not proof. Dismissing one only hides it from reports; "
        "it stays here and can be reopened.",
    }


class FindingPatch(BaseModel):
    state: Literal["dismissed", "open"]
    reason: Literal["false_alarm", "accepted_risk", "not_production", "other"] | None = None
    note: str | None = Field(default=None, max_length=200)


@router.patch("/v1/findings/{state_id}")
def update_finding(
    state_id: UUID,
    body: FindingPatch,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    row = _own_state(db, user, state_id)
    if body.state == "dismissed":
        if body.reason is None or body.reason not in DISMISS_REASONS:
            raise HTTPException(422, detail="Choose a reason for dismissing this finding.")
        row.state = "dismissed"
        row.dismiss_reason = body.reason
        row.dismiss_note = clean(body.note, 200) or None if body.note else None
        row.dismissed_at = datetime.now(timezone.utc)
        row.fixed_sha = row.fixed_at = None
    else:
        row.state = "open"
        row.dismiss_reason = row.dismiss_note = row.dismissed_at = None
    db.commit()
    return _item(row, None)

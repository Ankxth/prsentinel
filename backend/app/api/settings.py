"""Per-repository settings and the usage view (W2). Dashboard-facing, owner only.

  GET /v1/repos/{id}/settings   ignored paths, when to run, draft pull requests, public report
  PUT /v1/repos/{id}/settings   replace them (all fields are checked)
  GET /v1/repos/{id}/usage      AI tokens used today against the daily allowance
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.core.config import Settings, get_settings
from app.db.models.accounts import Repo, User
from app.db.session import get_db
from app.services import llm_usage, repo_settings

router = APIRouter(tags=["settings"])


def _own_repo(db: Session, user: User, repo_id: UUID) -> Repo:
    repo = db.scalar(select(Repo).where(Repo.id == repo_id, Repo.owner_user_id == user.id))
    if repo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    return repo


@router.get("/v1/repos/{repo_id}/settings")
def get_repo_settings(repo_id: UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return repo_settings.get(_own_repo(db, user, repo_id))


@router.put("/v1/repos/{repo_id}/settings")
def put_repo_settings(
    repo_id: UUID,
    body: repo_settings.SettingsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    repo = _own_repo(db, user, repo_id)
    result = repo_settings.save(repo, body)
    db.commit()
    return result


@router.get("/v1/repos/{repo_id}/usage")
def get_usage(
    repo_id: UUID,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    repo = _own_repo(db, user, repo_id)
    used = llm_usage.used_today(db, repo)
    return {
        "tokens_today": {
            "repo": {"used": used["repo"], "limit": settings.llm_daily_tokens_per_repo},
            "account": {"used": used["user"], "limit": settings.llm_daily_tokens_per_user},
        },
        "note": "Counted from 00:00 UTC. When an allowance is used up, tests and vulnerability "
        "checks say so instead of showing a result.",
    }

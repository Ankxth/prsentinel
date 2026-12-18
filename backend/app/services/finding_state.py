"""The life of a finding across runs (W2).

  - Every run that reports findings creates or refreshes one `finding_states` row per fingerprint.
  - A finding is "fixed" only when a push to the default branch was scanned by the same tool, the
    scanner ran, nothing was left out for being too many, and the fingerprint is gone. Pull request
    runs never mark anything fixed, because that branch may never be merged.
  - A fixed finding that comes back is open again. A dismissed finding stays dismissed.
  - Dismissed findings are counted, never listed, in the PR comment and on the run page.
"""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.accounts import Repo
from app.db.models.findings import Finding, FindingState
from app.db.models.runs import Run
from app.services import repo_settings


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_default_branch_push(run: Run, repo: Repo) -> bool:
    return run.event == "push" and run.ref == f"refs/heads/{repo.default_branch}"


def sync(
    db: Session,
    run: Run,
    repo: Repo,
    rows: list[Finding],
    ran_tools: set[str],
    omitted: int,
) -> None:
    """Bring the repo's finding states up to date with what this run reported."""
    ignored = repo_settings.get(repo)["ignored_paths"]
    existing = {
        s.fingerprint: s for s in db.scalars(select(FindingState).where(FindingState.repo_id == repo.id))
    }
    seen: set[str] = set()
    for row in rows:
        seen.add(row.fingerprint)
        state = existing.get(row.fingerprint)
        if state is None:
            db.add(
                FindingState(
                    repo_id=repo.id,
                    fingerprint=row.fingerprint,
                    tool=row.tool,
                    rule_id=row.rule_id,
                    severity=row.severity,
                    file=row.file,
                    line=row.line,
                    message=row.message,
                    state="open",
                    first_seen_sha=run.sha,
                    last_seen_sha=run.sha,
                    first_seen_at=_now(),
                    last_seen_at=_now(),
                )
            )
            continue
        state.severity, state.file, state.line, state.message = (
            row.severity, row.file, row.line, row.message,
        )
        state.last_seen_sha, state.last_seen_at = run.sha, _now()
        if state.state == "fixed":
            state.state, state.fixed_sha, state.fixed_at = "open", None, None

    if is_default_branch_push(run, repo) and omitted == 0:
        for state in existing.values():
            if (
                state.state == "open"
                and state.tool in ran_tools
                and state.fingerprint not in seen
                and not repo_settings.is_ignored(state.file, ignored)
            ):
                state.state, state.fixed_sha, state.fixed_at = "fixed", run.sha, _now()


def dismissed_fingerprints(db: Session, repo_id) -> set[str]:
    return set(
        db.scalars(
            select(FindingState.fingerprint).where(
                FindingState.repo_id == repo_id, FindingState.state == "dismissed"
            )
        )
    )

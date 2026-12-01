"""What anyone may see about a repository whose owner switched the public report on.

Deliberately small: test results and counts only. Never security findings, test code, failure
texts or run ids, so nobody can learn about an unfixed hole from the public page or the badge.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.accounts import Repo
from app.db.models.runs import Run
from app.services.run_view import build_run_view

MAX_PUBLIC_RUNS = 10

# state -> (badge text, colour)
BADGE_STATES = {
    "passing": ("passing", "#2ea043"),
    "attention": ("needs attention", "#cf222e"),
    "could_not_run": ("could not run", "#9a6700"),
    "running": ("running", "#0969da"),
    "no_runs": ("no runs yet", "#6e7781"),
    "off": ("not enabled", "#6e7781"),
}


def find_public_repo(db: Session, owner: str, name: str) -> Repo | None:
    """The repo, only if its owner switched the public report on. Same None for 'not there'."""
    repo = db.scalar(
        select(Repo).where(
            func.lower(Repo.github_owner) == owner.lower(),
            func.lower(Repo.github_name) == name.lower(),
        )
    )
    return repo if repo is not None and repo.public_report else None


def _counts(run: Run, db: Session) -> dict:
    view = build_run_view(run, db)
    totals = {"catches": 0, "flaky": 0, "odd": 0, "unreliable": 0, "new_fails": 0, "same": 0}
    tested = 0
    for fn in view["functions"]:
        if fn["status"] == "tested":
            tested += 1
        for kind in totals:
            totals[kind] += fn["counts"].get(kind, 0)
    return {"functions": len(view["functions"]), "functions_tested": tested, **totals}


def _state(run: Run | None, counts: dict | None) -> str:
    if run is None:
        return "no_runs"
    if run.status == "running":
        return "running"
    if run.status in ("failed", "could_not_run"):
        return "could_not_run"
    return "attention" if counts and counts["catches"] > 0 else "passing"


def badge_state(db: Session, repo: Repo) -> str:
    """Status of the newest finished run on the default branch (tests only)."""
    run = db.scalar(
        select(Run)
        .where(Run.repo_id == repo.id, Run.ref == f"refs/heads/{repo.default_branch}")
        .order_by(Run.started_at.desc())
        .limit(1)
    )
    return _state(run, _counts(run, db) if run is not None and run.status == "completed" else None)


def public_report(db: Session, repo: Repo) -> dict:
    runs = db.scalars(
        select(Run).where(Run.repo_id == repo.id).order_by(Run.started_at.desc()).limit(MAX_PUBLIC_RUNS)
    ).all()
    items = []
    for run in runs:
        counts = _counts(run, db) if run.status == "completed" else None
        items.append(
            {
                "sha": run.sha[:7],
                "event": run.event,
                "status": run.status,
                "state": _state(run, counts),
                "started_at": run.started_at,
                "counts": counts,
            }
        )
    return {
        "full_name": repo.full_name,
        "default_branch": repo.default_branch,
        "state": badge_state(db, repo),
        "runs": items,
        "note": "Tests are AI-generated. A test that catches a change is a hint, not proof. "
        "Security results are not shown on this public page.",
    }


def badge_svg(state: str) -> str:
    text, colour = BADGE_STATES.get(state, BADGE_STATES["off"])
    left = "PRSentinel"
    lw, rw = 7 * len(left) + 12, 7 * len(text) + 12
    w = lw + rw
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="20" role="img" '
        f'aria-label="{left}: {text}"><title>{left}: {text}</title>'
        f'<clipPath id="r"><rect width="{w}" height="20" rx="3" fill="#fff"/></clipPath>'
        f'<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#30363d"/>'
        f'<rect x="{lw}" width="{rw}" height="20" fill="{colour}"/></g>'
        f'<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
        f'font-size="11"><text x="{lw / 2}" y="14">{left}</text>'
        f'<text x="{lw + rw / 2}" y="14">{text}</text></g></svg>'
    )

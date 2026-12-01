"""Public pages, no sign-in. Only for repos whose owner switched the public report on.

  GET /badge/{owner}/{repo}.svg   a small status badge for a README (tests only)
  GET /public/{owner}/{repo}      the same facts as data, for the public report page

A repo that is unknown and a repo that is switched off give the same answer, so these
addresses cannot be used to find out who is registered.
"""

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import public_view

router = APIRouter(tags=["public"])

CACHE = "public, max-age=300"


@router.get("/badge/{owner}/{repo}.svg")
def badge(owner: str, repo: str, db: Session = Depends(get_db)):
    found = public_view.find_public_repo(db, owner, repo)
    state = public_view.badge_state(db, found) if found else "off"
    return Response(
        public_view.badge_svg(state), media_type="image/svg+xml", headers={"Cache-Control": CACHE}
    )


@router.get("/public/{owner}/{repo}")
def public_report(owner: str, repo: str, response: Response, db: Session = Depends(get_db)):
    found = public_view.find_public_repo(db, owner, repo)
    if found is None:
        raise HTTPException(status_code=404, detail="No public report for this repository.")
    response.headers["Cache-Control"] = CACHE
    return public_view.public_report(db, found)

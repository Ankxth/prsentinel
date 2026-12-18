"""Per-repository settings (W2), kept in `repos.settings`.

Defaults apply to anything not stored, so older repos keep working unchanged.
"""

import fnmatch
import posixpath
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.db.models.accounts import Repo

MAX_IGNORED = 20
RUN_ON = ("both", "pull_request", "push")

DEFAULTS = {
    "ignored_paths": [],
    "run_on": "both",
    "skip_drafts": False,
    "public_report": False,
}


class SettingsIn(BaseModel):
    ignored_paths: list[str] = Field(default_factory=list, max_length=MAX_IGNORED)
    run_on: Literal["both", "pull_request", "push"] = "both"
    skip_drafts: bool = False
    public_report: bool = False

    @field_validator("ignored_paths")
    @classmethod
    def clean_patterns(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            pattern = raw.strip().replace("\\", "/")
            while pattern.startswith("./"):
                pattern = pattern[2:]
            if not pattern:
                continue
            if len(pattern) > 200:
                raise ValueError("A path pattern is too long (200 characters at most).")
            if pattern.startswith("/") or ".." in pattern.split("/"):
                raise ValueError("Use paths relative to the repository, such as docs/ or *.md.")
            if pattern not in cleaned:
                cleaned.append(pattern)
        return cleaned


def get(repo: Repo) -> dict:
    """The repo's settings with defaults filled in. Bad stored values fall back to defaults."""
    stored = dict(repo.settings or {})
    out = {**DEFAULTS, **{k: v for k, v in stored.items() if k in DEFAULTS}}
    if out["run_on"] not in RUN_ON:
        out["run_on"] = "both"
    if not isinstance(out["ignored_paths"], list):
        out["ignored_paths"] = []
    out["ignored_paths"] = [p for p in out["ignored_paths"] if isinstance(p, str)][:MAX_IGNORED]
    out["skip_drafts"] = bool(out["skip_drafts"])
    out["public_report"] = bool(out["public_report"])
    return out


def save(repo: Repo, new: SettingsIn) -> dict:
    merged = {**dict(repo.settings or {}), **new.model_dump()}
    repo.settings = merged  # a new dict, so the change is noticed
    return get(repo)


def is_ignored(path: str | None, patterns: list[str]) -> bool:
    """A folder name (docs/ or docs) ignores everything in it; globs such as *.md or
    tests/*.py match the whole path, and a glob without a slash also matches any file name."""
    if not path or not patterns:
        return False
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    base = posixpath.basename(path)
    for pattern in patterns:
        folder = pattern.rstrip("/")
        if not any(ch in pattern for ch in "*?["):
            if path == folder or path.startswith(folder + "/"):
                return True
            if "/" not in folder and (base == folder or ("/" + folder + "/") in ("/" + path)):
                return True
            continue
        if fnmatch.fnmatchcase(path, pattern) or fnmatch.fnmatchcase(path, pattern.rstrip("/") + "/*"):
            return True
        if "/" not in pattern and fnmatch.fnmatchcase(base, pattern):
            return True
    return False

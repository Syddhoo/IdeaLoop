"""Demo auth: hardcoded users from JSON, role taken from the username prefix.

A username starting with "submitter" (any case) is a submitter, one starting with
"reviewer" is a reviewer. Reviewer -> submitter mapping comes from
data/reviewer_assignments.json.
"""
import json
from pathlib import Path

from idealoop import config

ROLE_SUBMITTER = "submitter"
ROLE_REVIEWER = "reviewer"


def get_role(username: str) -> str | None:
    name = username.strip().lower()
    if name.startswith(ROLE_REVIEWER):
        return ROLE_REVIEWER
    if name.startswith(ROLE_SUBMITTER):
        return ROLE_SUBMITTER
    return None


def load_users(path: Path | None = None) -> list[str]:
    """Accepts {"users": [...]} or a bare list; entries may be strings or {"username": ...}."""
    data = json.loads((path or config.USERS_FILE).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("users", [])
    users = [u["username"] if isinstance(u, dict) else u for u in data]
    return [u.strip() for u in users if isinstance(u, str) and u.strip()]


def load_assignments(path: Path | None = None) -> dict[str, list[str]]:
    data = json.loads((path or config.ASSIGNMENTS_FILE).read_text(encoding="utf-8"))
    return {reviewer: list(submitters) for reviewer, submitters in data.items()}


def submitters_for_reviewer(reviewer: str, assignments: dict[str, list[str]]) -> list[str]:
    for name, submitters in assignments.items():
        if name.lower() == reviewer.lower():
            return submitters
    return []


def reviewer_for_submitter(submitter: str, assignments: dict[str, list[str]]) -> str | None:
    for reviewer, submitters in assignments.items():
        if submitter.lower() in (s.lower() for s in submitters):
            return reviewer
    return None

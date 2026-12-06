"""
Deploy — Shared Git validation and branch matching helpers.
"""
import re

_BRANCH_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")


def sanitize_branch_name(branch: str | None, default: str = "main") -> str:
    """Validate and normalize a Git branch name, rejecting malformed or flag-like input."""
    if branch is None:
        return default
    cleaned = str(branch).strip()
    if not cleaned:
        return default
    if (
        cleaned.startswith("-")
        or ".." in cleaned
        or "//" in cleaned
        or cleaned.endswith("/")
        or cleaned.endswith(".lock")
        or not _BRANCH_RE.match(cleaned)
    ):
        raise ValueError(
            "Invalid branch name. Use letters, numbers, '.', '_', '/', or '-' (cannot start with '-')."
        )
    return cleaned


def branch_matches_project(push_branch: str, project_branch: str | None) -> bool:
    """Return True if a pushed Git branch matches the project's tracked branch."""
    expected = (project_branch or "main").strip() or "main"
    return push_branch == expected

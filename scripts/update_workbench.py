"""Safely fast-forward a teammate checkout to the latest public main branch."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse


RELEASE_BRANCH = "main"
CANONICAL_REPOSITORY = "ykopp/kol-workbench-public"
CANONICAL_HTTPS_URL = f"https://github.com/{CANONICAL_REPOSITORY}.git"
LEGACY_REPOSITORIES = frozenset({"ykopp/lumos-kol-workbench-public"})
TRUSTED_REPOSITORIES = frozenset({CANONICAL_REPOSITORY, *LEGACY_REPOSITORIES})


class UpdateError(RuntimeError):
    """Raised when updating could overwrite work or create a merge."""


@dataclass(frozen=True)
class UpdateResult:
    status: str
    before: str
    after: str


def _run_git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "git command failed").strip()
        raise UpdateError(detail[:800])
    return completed.stdout.strip()


def is_canonical_origin_url(url: str) -> bool:
    """Return whether a Git remote is a current or legacy official GitHub repository."""
    return _origin_repository(url) in TRUSTED_REPOSITORIES


def _origin_repository(url: str) -> str | None:
    value = (url or "").strip()
    if value.startswith("git@github.com:"):
        path = value.removeprefix("git@github.com:")
        return _normalize_repository_path(path)

    parsed = urlparse(value)
    if parsed.query or parsed.fragment or parsed.params:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme == "https":
        if parsed.hostname != "github.com" or parsed.username or parsed.password or port:
            return None
    elif parsed.scheme == "ssh":
        if parsed.hostname != "github.com" or parsed.username != "git" or parsed.password or port:
            return None
    else:
        return None
    return _normalize_repository_path(parsed.path)


def _normalize_repository_path(path: str) -> str:
    normalized = (path or "").strip().strip("/")
    if normalized.endswith(".git"):
        normalized = normalized[:-4]
    return normalized.lower()


def _migrate_legacy_origin(repo: Path, origin_url: str) -> None:
    if _origin_repository(origin_url) in LEGACY_REPOSITORIES:
        _run_git(repo, "remote", "set-url", "origin", CANONICAL_HTTPS_URL)


def update_repository(repo: Path | str) -> UpdateResult:
    """Fetch and fast-forward a clean main checkout without touching ignored data."""
    repo = Path(repo).resolve()
    if shutil.which("git") is None:
        raise UpdateError("Git is not installed or is not available in PATH.")
    if not (repo / ".git").exists():
        raise UpdateError(
            "This folder is not a Git clone. Clone the GitHub repository once before using one-click updates."
        )

    origin_url = _run_git(repo, "remote", "get-url", "origin")
    if not is_canonical_origin_url(origin_url):
        raise UpdateError(
            "The updater only trusts the canonical KOL Workbench GitHub origin. "
            f"Expected {CANONICAL_HTTPS_URL} or git@github.com:{CANONICAL_REPOSITORY}.git."
        )
    _migrate_legacy_origin(repo, origin_url)

    branch = _run_git(repo, "branch", "--show-current")
    if branch != RELEASE_BRANCH:
        raise UpdateError(
            f"The updater only updates '{RELEASE_BRANCH}'. Current branch: '{branch or 'detached HEAD'}'."
        )

    tracked_changes = _run_git(repo, "status", "--porcelain", "--untracked-files=no")
    if tracked_changes:
        raise UpdateError(
            "Tracked source files have local changes. The updater stopped to avoid overwriting them."
        )

    before = _run_git(repo, "rev-parse", "HEAD")
    _run_git(repo, "fetch", "--prune", "origin", RELEASE_BRANCH)
    remote = _run_git(repo, "rev-parse", f"origin/{RELEASE_BRANCH}")
    if before == remote:
        return UpdateResult(status="current", before=before, after=before)

    _run_git(repo, "merge", "--ff-only", f"origin/{RELEASE_BRANCH}")
    after = _run_git(repo, "rev-parse", "HEAD")
    return UpdateResult(status="updated", before=before, after=after)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Safely update KOL Workbench")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)

    try:
        result = update_repository(args.repo)
    except UpdateError as exc:
        print(f"Update stopped: {exc}")
        return 1

    if result.status == "current":
        print(f"KOL Workbench is already current ({result.after[:8]}).")
    else:
        print(f"Updated KOL Workbench: {result.before[:8]} -> {result.after[:8]}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Safely fast-forward a teammate checkout to the latest public main branch."""

from __future__ import annotations

import argparse
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


RELEASE_BRANCH = "main"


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


def update_repository(repo: Path | str) -> UpdateResult:
    """Fetch and fast-forward a clean main checkout without touching ignored data."""
    repo = Path(repo).resolve()
    if shutil.which("git") is None:
        raise UpdateError("Git is not installed or is not available in PATH.")
    if not (repo / ".git").exists():
        raise UpdateError(
            "This folder is not a Git clone. Clone the GitHub repository once before using one-click updates."
        )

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
    parser = argparse.ArgumentParser(description="Safely update Lumos KOL Workbench")
    parser.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    args = parser.parse_args(argv)

    try:
        result = update_repository(args.repo)
    except UpdateError as exc:
        print(f"Update stopped: {exc}")
        return 1

    if result.status == "current":
        print(f"Lumos KOL Workbench is already current ({result.after[:8]}).")
    else:
        print(f"Updated Lumos KOL Workbench: {result.before[:8]} -> {result.after[:8]}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

import subprocess

import pytest

from scripts.update_workbench import UpdateError, update_repository


def _git(repo, *args):
    return subprocess.run(
        ["git", *args],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.strip()


def _teammate_clone(tmp_path):
    remote = tmp_path / "remote.git"
    seed = tmp_path / "seed"
    teammate = tmp_path / "teammate"
    remote.mkdir()
    seed.mkdir()
    _git(remote, "init", "--bare")
    _git(seed, "init", "-b", "main")
    _git(seed, "config", "user.name", "Lumos Test")
    _git(seed, "config", "user.email", "test@example.invalid")
    (seed / ".gitignore").write_text(".env\ndata/\n", encoding="utf-8")
    (seed / "version.txt").write_text("v1\n", encoding="utf-8")
    _git(seed, "add", ".")
    _git(seed, "commit", "-m", "initial")
    _git(seed, "remote", "add", "origin", str(remote))
    _git(seed, "push", "-u", "origin", "main")
    _git(remote, "symbolic-ref", "HEAD", "refs/heads/main")
    _git(tmp_path, "clone", "--branch", "main", str(remote), str(teammate))
    return seed, teammate


def test_update_repository_fast_forwards_and_preserves_ignored_local_data(tmp_path):
    seed, teammate = _teammate_clone(tmp_path)
    (teammate / ".env").write_text("TEAM_SECRET=local-only\n", encoding="utf-8")
    (teammate / "data").mkdir()
    (teammate / "data" / "candidates.db").write_text("local database", encoding="utf-8")

    (seed / "version.txt").write_text("v2\n", encoding="utf-8")
    _git(seed, "add", "version.txt")
    _git(seed, "commit", "-m", "release v2")
    _git(seed, "push", "origin", "main")

    result = update_repository(teammate)

    assert result.status == "updated"
    assert (teammate / "version.txt").read_text(encoding="utf-8") == "v2\n"
    assert (teammate / ".env").read_text(encoding="utf-8") == "TEAM_SECRET=local-only\n"
    assert (teammate / "data" / "candidates.db").read_text(encoding="utf-8") == "local database"

    assert update_repository(teammate).status == "current"


def test_update_repository_stops_for_tracked_source_changes(tmp_path):
    _, teammate = _teammate_clone(tmp_path)
    (teammate / "version.txt").write_text("local edit\n", encoding="utf-8")

    with pytest.raises(UpdateError, match="local changes"):
        update_repository(teammate)

    assert (teammate / "version.txt").read_text(encoding="utf-8") == "local edit\n"


def test_update_repository_only_updates_main(tmp_path):
    _, teammate = _teammate_clone(tmp_path)
    _git(teammate, "switch", "-c", "work")

    with pytest.raises(UpdateError, match="only updates 'main'"):
        update_repository(teammate)

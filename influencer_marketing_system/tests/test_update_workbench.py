import subprocess
import tomllib
from pathlib import Path

import pytest

import scripts.update_workbench as update_workbench
from scripts.update_workbench import UpdateError, is_canonical_origin_url, update_repository


ROOT = Path(__file__).resolve().parents[2]
CANONICAL_HTTPS_URL = "https://github.com/ykopp/kol-workbench-public.git"
LEGACY_HTTPS_URL = "https://github.com/ykopp/lumos-kol-workbench-public.git"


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
    _git(seed, "config", "user.name", "KOL Workbench Test")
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


@pytest.fixture
def allow_local_test_origin(monkeypatch):
    monkeypatch.setattr(update_workbench, "is_canonical_origin_url", lambda _url: True)


@pytest.mark.parametrize(
    "url",
    [
        CANONICAL_HTTPS_URL,
        "https://github.com/ykopp/kol-workbench-public",
        "git@github.com:ykopp/kol-workbench-public.git",
        "ssh://git@github.com/ykopp/kol-workbench-public.git",
    ],
)
def test_canonical_origin_urls_are_accepted(url):
    assert is_canonical_origin_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        LEGACY_HTTPS_URL,
        "git@github.com:ykopp/lumos-kol-workbench-public.git",
    ],
)
def test_legacy_official_origin_urls_are_accepted_for_migration(url):
    assert is_canonical_origin_url(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/ykopp/kol-workbench-public.git",
        "https://github.example.com/ykopp/kol-workbench-public.git",
        "https://github.com:notaport/ykopp/kol-workbench-public.git",
        "https://github.com/other/kol-workbench-public.git",
        "https://user@github.com/ykopp/kol-workbench-public.git",
        "git@evil.example:ykopp/kol-workbench-public.git",
        "/tmp/kol-workbench-public.git",
    ],
)
def test_noncanonical_origin_urls_are_rejected(url):
    assert is_canonical_origin_url(url) is False


def test_update_repository_fast_forwards_and_preserves_ignored_local_data(
    tmp_path,
    allow_local_test_origin,
):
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


def test_update_repository_stops_for_tracked_source_changes(
    tmp_path,
    allow_local_test_origin,
):
    _, teammate = _teammate_clone(tmp_path)
    (teammate / "version.txt").write_text("local edit\n", encoding="utf-8")

    with pytest.raises(UpdateError, match="local changes"):
        update_repository(teammate)

    assert (teammate / "version.txt").read_text(encoding="utf-8") == "local edit\n"


def test_update_repository_only_updates_main(tmp_path, allow_local_test_origin):
    _, teammate = _teammate_clone(tmp_path)
    _git(teammate, "switch", "-c", "work")

    with pytest.raises(UpdateError, match="only updates 'main'"):
        update_repository(teammate)


def test_update_repository_rejects_untrusted_origin_before_fetch(tmp_path):
    _, teammate = _teammate_clone(tmp_path)
    _git(teammate, "remote", "set-url", "origin", "https://example.com/untrusted.git")

    with pytest.raises(UpdateError, match="only trusts the canonical"):
        update_repository(teammate)


def test_update_repository_rejects_rewritten_canonical_origin(tmp_path):
    _, teammate = _teammate_clone(tmp_path)
    local_origin = Path(_git(teammate, "config", "--get", "remote.origin.url")).resolve().as_uri()
    _git(teammate, "remote", "set-url", "origin", CANONICAL_HTTPS_URL)
    _git(teammate, "config", f"url.{local_origin}.insteadOf", CANONICAL_HTTPS_URL)

    assert _git(teammate, "remote", "get-url", "origin") == local_origin
    with pytest.raises(UpdateError, match="only trusts the canonical"):
        update_repository(teammate)


def test_update_repository_migrates_legacy_origin_before_fetch(tmp_path):
    _, teammate = _teammate_clone(tmp_path)
    update_workbench._migrate_legacy_origin(teammate, LEGACY_HTTPS_URL)
    assert _git(teammate, "remote", "get-url", "origin") == CANONICAL_HTTPS_URL


def test_local_launchers_bind_loopback_and_repair_managed_environment():
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["server"]["address"] == "127.0.0.1"
    assert config["client"]["toolbarMode"] == "viewer"

    mac_launcher = (ROOT / "launch.command").read_text(encoding="utf-8")
    windows_launcher = (ROOT / "launch_windows.bat").read_text(encoding="utf-8")
    start_launcher = (ROOT / "start.command").read_text(encoding="utf-8")

    for launcher in (mac_launcher, windows_launcher):
        assert "server.address 127.0.0.1" in launcher
        assert "sys.version_info >= (3, 11)" in launcher
        assert "ensurepip --upgrade" in launcher
    assert 'exec "$SCRIPT_DIR/launch.command"' in start_launcher


def test_update_launchers_validate_python_version():
    for filename in ("update.command", "update_windows.bat"):
        launcher = (ROOT / filename).read_text(encoding="utf-8")
        assert "sys.version_info >= (3, 11)" in launcher

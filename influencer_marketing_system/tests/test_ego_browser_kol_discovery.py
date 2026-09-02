import json
import subprocess

from influencer_marketing_system.layer1_collection.sources.ego_browser_kol_discovery import (
    EgoBrowserKOLDiscoverySource,
    _RESULT_MARKER,
)
from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import (
    SkillKOLDiscoverySource,
)


def test_browser_fallback_parses_strict_platform_results(tmp_path, monkeypatch):
    parser = SkillKOLDiscoverySource(kol_pr_dir=tmp_path)

    def runner(*args, **kwargs):
        payload = {
            "rows": [
                {
                    "query": "site:instagram.com urban cycling creator",
                    "url": "https://www.instagram.com/cityrider/",
                    "title": "City Rider (@cityrider)",
                    "snippet": "Urban cycling creator 12.5K followers",
                },
                {
                    "query": "site:instagram.com urban cycling creator",
                    "url": "https://example.com/instagram.com/not-a-profile",
                    "title": "Noise",
                    "snippet": "Urban cycling creator",
                },
            ],
            "failures": [],
        }
        return subprocess.CompletedProcess(args[0], 0, _RESULT_MARKER + json.dumps(payload), "")

    source = EgoBrowserKOLDiscoverySource(evidence_parser=parser, runner=runner)
    monkeypatch.setattr(source, "is_installed", lambda: True)
    monkeypatch.setattr(source, "executable", lambda: "/tmp/ego-browser")

    profiles = source.discover_profiles(
        platform="instagram",
        market="North America",
        queries=["site:instagram.com urban cycling creator"],
        relevance_terms=["urban cycling"],
    )

    assert [profile.handle for profile in profiles] == ["cityrider"]
    assert profiles[0].followers == 12_500
    assert profiles[0].source == "ego_browser_google"
    assert source.last_summary["status"] == "ok"


def test_browser_fallback_surfaces_captcha_without_false_zero(monkeypatch):
    payload = {
        "rows": [],
        "failures": [
            {
                "query": "site:tiktok.com helmet creator",
                "code": "captcha",
                "message": "manual verification required",
            }
        ],
    }
    source = EgoBrowserKOLDiscoverySource(
        runner=lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, _RESULT_MARKER + json.dumps(payload), ""
        )
    )
    monkeypatch.setattr(source, "is_installed", lambda: True)
    monkeypatch.setattr(source, "executable", lambda: "/tmp/ego-browser")

    assert source.discover_profiles(
        platform="tiktok",
        market="Global",
        queries=["site:tiktok.com helmet creator"],
    ) == []
    assert source.last_summary["status"] == "captcha"
    assert source.last_query_diagnostics[0]["status"] == "captcha"


def test_browser_fallback_maps_content_result_author_to_creator_profile(tmp_path, monkeypatch):
    parser = SkillKOLDiscoverySource(kol_pr_dir=tmp_path)
    payload = {
        "rows": [
            {
                "query": "site:instagram.com urban cycling creator",
                "url": "https://www.instagram.com/reel/abc123/",
                "title": "Urban cycling commute review",
                "snippet": "Urban cycling commute review\nInstagram · cityrider\n1.2K likes",
            }
        ],
        "failures": [],
    }
    source = EgoBrowserKOLDiscoverySource(
        evidence_parser=parser,
        runner=lambda *args, **kwargs: subprocess.CompletedProcess(
            args[0], 0, _RESULT_MARKER + json.dumps(payload), ""
        ),
    )
    monkeypatch.setattr(source, "is_installed", lambda: True)
    monkeypatch.setattr(source, "executable", lambda: "/tmp/ego-browser")

    profiles = source.discover_profiles(
        platform="instagram",
        market="North America",
        queries=["site:instagram.com urban cycling creator"],
        relevance_terms=["urban cycling"],
    )

    assert [profile.handle for profile in profiles] == ["cityrider"]
    assert profiles[0].profile_url == "https://www.instagram.com/cityrider/"
    assert source.last_evidence_links[profiles[0].creator_id] == [
        "https://www.instagram.com/reel/abc123/"
    ]


def test_browser_fallback_has_hard_subprocess_timeout(monkeypatch):
    def runner(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])

    source = EgoBrowserKOLDiscoverySource(runner=runner, timeout_sec=5)
    monkeypatch.setattr(source, "is_installed", lambda: True)
    monkeypatch.setattr(source, "executable", lambda: "/tmp/ego-browser")

    assert source.discover_profiles(
        platform="instagram",
        market="Global",
        queries=["site:instagram.com helmet creator"],
    ) == []
    assert source.last_summary["error_code"] == "timeout"

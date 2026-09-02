import json
import subprocess

from influencer_marketing_system.layer1_collection.sources.instagram_opencli import (
    InstagramOpenCLISource,
)
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.utils import extract_handle


def _completed(command, payload=None, *, returncode=0, stderr=""):
    return subprocess.CompletedProcess(
        command,
        returncode,
        stdout=json.dumps(payload if payload is not None else []),
        stderr=stderr,
    )


def test_instagram_route_urls_are_not_treated_as_creator_handles():
    for route in ("p", "reel", "reels", "tv", "explore", "stories", "accounts"):
        assert extract_handle(
            f"https://www.instagram.com/{route}/example/",
            "instagram",
        ) == ""

    assert (
        extract_handle("https://www.instagram.com/commuterjane/", "instagram")
        == "commuterjane"
    )


def test_opencli_discovers_topic_supported_profile_without_fake_content_evidence():
    commands = []

    def fake_runner(command, **kwargs):
        commands.append(command)
        if "search" in command:
            return _completed(
                command,
                [
                    {
                        "username": "cityrider",
                        "name": "Casey Rider",
                        "url": "https://www.instagram.com/cityrider",
                    }
                ],
            )
        if "profile" in command:
            return _completed(
                command,
                [
                    {
                        "username": "cityrider",
                        "name": "Casey Rider",
                        "bio": "Independent urban cycling creator and bike commuter.",
                        "followers": 24500,
                        "posts": 418,
                        "url": "https://www.instagram.com/cityrider",
                    }
                ],
            )
        return _completed(
            command,
            [
                {
                    "caption": "My review of a safer commuter helmet",
                    "likes": 340,
                    "comments": 19,
                    "date": "2026-07-20",
                }
            ],
        )

    source = InstagramOpenCLISource(runner=fake_runner)
    profiles, evidence = source.discover_profiles(
        queries=["urban cycling"],
        market="North America",
        relevance_terms=["urban cycling", "bike commuter"],
        max_results=5,
    )

    assert len(profiles) == 1
    assert profiles[0].followers == 24500
    assert profiles[0].account_type == "creator"
    assert profiles[0].source == "instagram_agent_reach_opencli"
    assert evidence[profiles[0].creator_id] == ["https://www.instagram.com/cityrider"]
    assert source.fetch_content(profiles[0].profile_url) == []
    assert source.last_summary["recent_signals_are_content_evidence"] is False
    assert all("-f" in command and "json" in command for command in commands)


def test_opencli_search_html_response_is_explicit_source_error():
    def fake_runner(command, **kwargs):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr="SyntaxError: Unexpected token '<', \"<!DOCTYPE \"... is not valid JSON",
        )

    source = InstagramOpenCLISource(runner=fake_runner)
    profiles, evidence = source.discover_profiles(
        queries=["urban cycling", "bike commuting"],
        market="Global",
        relevance_terms=["urban cycling"],
        max_results=5,
    )

    assert profiles == []
    assert evidence == {}
    assert source.last_summary["status"] == "error"
    assert source.last_summary["query_diagnostics"] == [
        {
            "query": "urban cycling",
            "status": "error",
            "result_count": 0,
            "error_code": "schema_drift_or_login_response",
        }
    ]


def test_opencli_uses_recent_feed_when_profile_bio_is_generic():
    def fake_runner(command, **kwargs):
        if "search" in command:
            return _completed(command, [{"username": "genericrider"}])
        if "profile" in command:
            return _completed(
                command,
                [
                    {
                        "username": "genericrider",
                        "name": "Alex",
                        "bio": "Sharing everyday life",
                        "url": "https://www.instagram.com/genericrider",
                    }
                ],
            )
        return _completed(
            command,
            [{"caption": "Urban cycling commute and bike helmet review"}],
        )

    source = InstagramOpenCLISource(runner=fake_runner)
    profiles, evidence = source.discover_profiles(
        queries=["urban cycling"],
        market="North America",
        relevance_terms=["urban cycling", "bike helmet"],
        max_results=3,
    )

    assert [profile.handle for profile in profiles] == ["genericrider"]
    assert profiles[0].content_categories == ["urban cycling", "bike helmet"]
    assert evidence[profiles[0].creator_id] == [profiles[0].profile_url]
    assert source.last_summary["recent_signal_count"] == 1
    assert source.last_summary["recent_signals_are_content_evidence"] is False


def test_opencli_enriches_existing_profile_but_keeps_profile_evidence_boundary():
    def fake_runner(command, **kwargs):
        if "profile" in command:
            return _completed(
                command,
                [
                    {
                        "username": "commuterjane",
                        "name": "Jane Rider",
                        "bio": "Independent cycling reviewer",
                        "followers": 12000,
                        "posts": 90,
                        "url": "https://www.instagram.com/commuterjane",
                    }
                ],
            )
        return _completed(command, [{"caption": "I tested this city bike helmet"}])

    profile = CreatorProfile(
        creator_id="instagram_commuterjane",
        name="@commuterjane",
        handle="commuterjane",
        platform="instagram",
        profile_url="https://www.instagram.com/commuterjane",
        market="Needs Review",
        source="public_web",
        account_type="unknown",
        kol_eligibility="needs_review",
    )
    source = InstagramOpenCLISource(runner=fake_runner)
    enriched = source.enrich_profiles(
        [profile],
        relevance_terms=["city bike", "bike helmet"],
        max_profiles=1,
    )

    assert enriched[0].followers == 12000
    assert enriched[0].account_type == "creator"
    assert enriched[0].kol_eligibility == "eligible"
    assert enriched[0].market == "Needs Review"
    assert enriched[0].source.endswith("instagram_agent_reach_opencli")
    assert source.last_summary["profile_enrichment"]["recent_signals_are_content_evidence"] is False

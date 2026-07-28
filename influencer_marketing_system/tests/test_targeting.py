from influencer_marketing_system.scripts.team_quickstart import (
    build_team_search_queries,
    run_team_quick_search,
)
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.targeting import TargetingCriteria, evaluate_targeting


def test_targeting_criteria_normalizes_values_and_follower_range():
    criteria = TargetingCriteria.from_dict(
        {
            "creator_types": "Reviewer, Tech, unknown",
            "audience_interests": "urban cycling, e-bike safety, urban cycling",
            "audience_focus": "All Genders",
            "follower_min": 100_000,
            "follower_max": 10_000,
        }
    )

    assert criteria.creator_types == ("reviewer", "tech")
    assert criteria.audience_interests == ("urban cycling", "e-bike safety")
    assert criteria.audience_focus == "all_genders"
    assert (criteria.follower_min, criteria.follower_max) == (10_000, 100_000)


def test_targeting_matches_explicit_age_and_keeps_unknown_audience_separate():
    profile = CreatorProfile(
        name="City Gear Reviewer",
        handle="citygear",
        platform="youtube",
        followers=25_000,
        bio="I am 32 years old and review urban cycling technology.",
        content_categories=["Review", "Tech"],
    )
    criteria = TargetingCriteria.from_dict(
        {
            "creator_types": ["reviewer"],
            "creator_age_band": "25-34",
            "audience_age_band": "18-24",
            "follower_min": 10_000,
            "follower_max": 50_000,
        }
    )

    result = evaluate_targeting(profile, criteria)

    assert result["target_match_status"] == "partial_match"
    assert result["target_match_score"] == 100.0
    assert result["target_evidence_coverage"] == 75.0
    assert "audience_age" in result["target_unknown_fields"]


def test_targeting_does_not_turn_missing_age_or_followers_into_low_performance():
    profile = CreatorProfile(
        name="Urban Rider",
        platform="instagram",
        bio="Urban cycling creator.",
    )
    criteria = TargetingCriteria.from_dict(
        {
            "creator_age_band": "35-44",
            "audience_focus": "women",
            "follower_min": 10_000,
        }
    )

    result = evaluate_targeting(profile, criteria)

    assert result["target_match_status"] == "evidence_insufficient"
    assert result["target_match_score"] == ""
    assert result["target_evidence_coverage"] == 0.0
    assert set(result["target_unknown_fields"].split(" | ")) == {
        "creator_age",
        "audience_focus",
        "followers",
    }


def test_targeting_hints_change_search_query_without_replacing_product_topic():
    queries = build_team_search_queries(
        "instagram",
        "North America",
        "smart bike helmet",
        max_queries=4,
        targeting={
            "creator_types": ["reviewer"],
            "audience_interests": ["urban commuting"],
            "content_language": "spanish",
        },
    )

    assert "smart bike helmet" in queries[0]
    assert any("smart cycling helmet" in query for query in queries)
    assert any("product reviewer" in query for query in queries)
    assert any("urban commuting" in query for query in queries)
    assert any("Spanish language creator" in query for query in queries)


def test_evidence_only_mode_keeps_only_fully_verified_target_match(tmp_path):
    result = run_team_quick_search(
        platform="youtube",
        market="North America",
        topic="bike helmet",
        max_results=5,
        max_queries=4,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        search_results=[
            {
                "title": "I am 32 years old: bike helmet review",
                "snippet": "Independent product reviewer tests bike helmet technology.",
                "url": "https://www.youtube.com/watch?v=match-one",
                "creator": "Verified Reviewer",
                "creator_url": "https://www.youtube.com/@verifiedreviewer",
                "followers": 25_000,
            },
            {
                "title": "Bike helmet review",
                "snippet": "Independent product reviewer tests cycling gear.",
                "url": "https://www.youtube.com/watch?v=unknown-age",
                "creator": "Unknown Age Reviewer",
                "creator_url": "https://www.youtube.com/@unknownagereviewer",
                "followers": 25_000,
            },
        ],
        targeting={
            "creator_types": ["reviewer"],
            "creator_age_band": "25-34",
            "follower_min": 10_000,
            "follower_max": 50_000,
            "mode": "evidence_only",
        },
    )

    assert len(result.rows) == 1
    assert result.rows[0]["handle"] == "verifiedreviewer"
    assert result.rows[0]["target_match_status"] == "matched"
    assert result.rows[0]["target_evidence_coverage"] == 100.0


def test_english_targeting_ignores_generated_discovery_boilerplate(tmp_path):
    result = run_team_quick_search(
        platform="youtube",
        market="Global",
        topic="casco bicicleta",
        max_results=2,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        search_results=[
            {
                "title": "Prueba de casco bicicleta",
                "snippet": "Analisis de seguridad para ciclistas urbanos.",
                "url": "https://www.youtube.com/watch?v=spanish-only",
                "creator": "Ciclismo Hoy",
                "creator_url": "https://www.youtube.com/@ciclismohoy",
                "channel_description": "Canal sobre ciclismo y seguridad.",
            }
        ],
        targeting={"content_language": "english", "mode": "evidence_only"},
    )

    assert result.rows == []
    assert result.warnings[-1].startswith("Evidence-only targeting may have removed")

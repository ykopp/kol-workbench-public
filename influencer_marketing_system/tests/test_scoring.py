from datetime import date

from influencer_marketing_system.layer3_outreach.recommendation.scoring import calculate_cooperation_score
from influencer_marketing_system.shared.models import CreatorProfile


def test_recent_high_view_creator_is_not_low_priority():
    profile = CreatorProfile(
        creator_id="recent_creator",
        name="Recent Creator",
        platform="youtube",
        followers=80_000,
        total_posts=120,
        market="North America",
        content_categories=["Review", "E-bike", "Commuter lifestyle"],
    )
    analysis = {
        "content_quality_score": 82,
        "content_spread_score": 88,
        "audience_match_score": 84,
        "scoring_confidence": 0.9,
        "data_quality_flags": [],
        "score_detail": {
            "content_count": 3,
            "evidence": [
                {
                    "title": "Best Smart Helmet Review",
                    "url": "https://www.youtube.com/watch?v=abc123",
                    "views": 120_000,
                    "likes": 5_000,
                    "engagement_rate": 4.2,
                    "published_at": date.today().isoformat(),
                    "data_quality_flags": [],
                }
            ],
        },
    }

    score = calculate_cooperation_score(profile, analysis)

    assert score["priority"] in {"P0", "P1"}
    assert score["recency_status"] != "unknown_recency"
    assert score["recommended_objective"] in {
        "awareness",
        "review_authority",
        "conversion",
        "competitor_audience",
    }
    assert score["evidence_links"] == ["https://www.youtube.com/watch?v=abc123"]


def test_evidence_backed_performance_outranks_profile_only_followers():
    high_performer = CreatorProfile(
        creator_id="high_performer",
        name="Evidence Backed Creator",
        platform="youtube",
        followers=35_000,
        total_posts=90,
        market="North America",
        content_categories=["E-bike", "Commuter", "Review"],
    )
    profile_only_large_creator = CreatorProfile(
        creator_id="profile_only_large",
        name="Profile Only Large Creator",
        platform="youtube",
        followers=850_000,
        total_posts=800,
        market="North America",
        content_categories=["Cycling", "Outdoor"],
    )

    evidence_backed_score = calculate_cooperation_score(
        high_performer,
        {
            "content_quality_score": 88,
            "content_spread_score": 92,
            "audience_match_score": 86,
            "scoring_confidence": 0.92,
            "score_detail": {
                "content_count": 4,
                "evidence": [
                    {
                        "title": "E-bike commuter helmet review",
                        "url": "https://www.youtube.com/watch?v=highperformer",
                        "views": 180_000,
                        "likes": 7_200,
                        "engagement_rate": 4.0,
                        "published_at": date.today().isoformat(),
                    }
                ],
            },
        },
    )
    profile_only_score = calculate_cooperation_score(profile_only_large_creator, {})
    priority_rank = {"P0": 0, "P1": 1, "P2": 2, "reserve": 3}

    assert evidence_backed_score["total_score"] > profile_only_score["total_score"]
    assert priority_rank[evidence_backed_score["priority"]] < priority_rank[profile_only_score["priority"]]
    assert evidence_backed_score["priority"] in {"P0", "P1"}
    assert profile_only_score["priority"] == "reserve"
    assert "needs_manual_review" in profile_only_score["data_quality_notes"]


def test_missing_dates_are_marked_unknown_recency():
    profile = CreatorProfile(creator_id="unknown", name="Unknown", platform="youtube", followers=20_000)
    score = calculate_cooperation_score(profile, {"score_detail": {"evidence": [{"title": "No date"}]}})

    assert score["recency_status"] == "unknown_recency"
    assert "unknown_recency" in score["data_quality_notes"]


def test_normalized_relative_import_date_counts_as_known_recency():
    profile = CreatorProfile(creator_id="recent_import", name="Recent Import", platform="youtube", followers=20_000)
    score = calculate_cooperation_score(
        profile,
        {
            "score_detail": {
                "evidence": [
                    {
                        "title": "Recent review",
                        "url": "https://www.youtube.com/watch?v=recent",
                        "published_at": date.today().isoformat(),
                    }
                ]
            }
        },
    )

    assert score["recency_status"] == "known_recent"
    assert "unknown_recency" not in score["data_quality_notes"]


def test_missing_published_at_uses_unknown_recency_not_a_proxy_score():
    profile = CreatorProfile(
        creator_id="missing_date_strong_profile",
        name="Missing Date Strong Profile",
        platform="youtube",
        followers=75_000,
        total_posts=700,
        market="North America",
        content_categories=["E-bike", "Review"],
    )
    analysis = {
        "content_quality_score": 91,
        "content_spread_score": 93,
        "audience_match_score": 97,
        "scoring_confidence": 0.9,
        "score_detail": {
            "content_count": 6,
            "evidence": [
                {
                    "title": "High-view helmet review without a publish date",
                    "url": "https://www.youtube.com/watch?v=missingdate",
                    "views": 160_000,
                    "likes": 6_000,
                }
            ],
        },
    }

    score = calculate_cooperation_score(profile, analysis)

    assert score["recency_status"] == "unknown_recency"
    assert score["dimensions"]["recency"] == 35.0
    assert score["dimensions"]["recency"] != analysis["audience_match_score"]
    assert score["dimensions"]["recency"] != score["dimensions"]["frequency"]
    assert score["scoring_confidence"] < analysis["scoring_confidence"]
    assert "unknown_recency" in score["data_quality_notes"]


def test_low_evidence_instagram_candidate_requires_manual_review():
    profile = CreatorProfile(
        creator_id="instagram_unknown",
        name="@unknown",
        handle="unknown",
        platform="instagram",
        followers=None,
        market="North America / Needs Review",
        confidence=0.50,
        source="live_web_search",
    )

    score = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 55,
            "content_spread_score": 55,
            "audience_match_score": 65,
            "scoring_confidence": 0.45,
            "score_detail": {"content_count": 0, "evidence": []},
        },
    )

    assert score["priority"] == "reserve"
    assert score["suggested_collab_type"] == "manual_review"
    assert score["total_score"] <= 39
    assert score["budget_range_usd"] == "Needs Review"
    assert "needs_manual_review" in score["data_quality_notes"]


def test_missing_l2_analysis_is_low_confidence_manual_review_for_any_platform():
    profile = CreatorProfile(
        creator_id="youtube_no_l2",
        name="No L2 Creator",
        platform="youtube",
        followers=45_000,
        market="North America",
    )

    score = calculate_cooperation_score(profile, {})

    assert score["priority"] == "reserve"
    assert score["suggested_collab_type"] == "manual_review"
    assert score["scoring_confidence"] <= 0.35
    assert score["total_score"] <= 39
    assert score["budget_range_usd"] == "Needs Review"
    assert "missing_l2_analysis" in score["data_quality_notes"]
    assert "missing_content_evidence" in score["data_quality_notes"]


def test_scored_but_no_evidence_stays_manual_review_not_normal_priority():
    profile = CreatorProfile(
        creator_id="youtube_no_evidence",
        name="No Evidence Creator",
        platform="youtube",
        followers=120_000,
        market="North America",
    )

    score = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 80,
            "content_spread_score": 85,
            "audience_match_score": 82,
            "scoring_confidence": 0.9,
            "score_detail": {"content_count": 3, "evidence": []},
        },
    )

    assert score["priority"] == "reserve"
    assert score["suggested_collab_type"] == "manual_review"
    assert score["total_score"] <= 39
    assert score["scoring_confidence"] <= 0.35
    notes = score["data_quality_notes"]
    assert "missing_content_evidence" in notes
    assert "needs_manual_review" in notes
    assert "low_performance" not in notes
    assert "poor_performance" not in notes
    assert "underperforming" not in notes


def test_url_and_date_without_performance_metrics_stays_manual_review():
    profile = CreatorProfile(
        creator_id="youtube_url_only",
        name="URL Only Creator",
        platform="youtube",
        followers=100_000,
    )

    score = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 90,
            "content_spread_score": 90,
            "audience_match_score": 90,
            "scoring_confidence": 0.9,
            "score_detail": {
                "content_count": 1,
                "evidence": [
                    {
                        "url": "https://www.youtube.com/watch?v=urlonly",
                        "published_at": date.today().isoformat(),
                    }
                ],
            },
        },
    )

    assert score["review_status"] == "Needs Review"
    assert score["priority"] == "reserve"
    assert score["estimated_budget_usd"] == 0
    assert score["budget_range_usd"] == "Needs Review"
    assert score["score_explanation"]["evidence_backed_performance"]["status"] == "unknown"
    assert "missing_performance_evidence" in score["data_quality_notes"]


def test_unknown_followers_force_manual_review_without_nano_budget():
    profile = CreatorProfile(
        creator_id="youtube_unknown_followers",
        name="Unknown Followers Creator",
        platform="youtube",
        followers=None,
    )

    score = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 90,
            "content_spread_score": 90,
            "audience_match_score": 90,
            "scoring_confidence": 0.9,
            "score_detail": {
                "content_count": 1,
                "evidence": [
                    {
                        "url": "https://www.youtube.com/watch?v=unknownfollowers",
                        "views": 250_000,
                        "likes": 10_000,
                        "published_at": date.today().isoformat(),
                    }
                ],
            },
        },
    )

    assert score["review_status"] == "Needs Review"
    assert score["priority"] == "reserve"
    assert score["follower_tier"] == "unknown"
    assert score["estimated_budget_usd"] == 0
    assert score["budget_range_usd"] == "Needs Review"
    assert "missing_followers" in score["data_quality_notes"]


def test_budget_model_uses_content_type_multiplier():
    profile = CreatorProfile(
        creator_id="budget_creator",
        name="Budget Creator",
        platform="youtube",
        followers=80_000,
        content_categories=[],
    )
    base_analysis = {
        "content_quality_score": 70,
        "content_spread_score": 72,
        "audience_match_score": 68,
        "scoring_confidence": 0.9,
        "score_detail": {
            "evidence": [
                {
                    "title": "Creator content",
                    "url": "https://www.youtube.com/watch?v=budget",
                    "views": 40_000,
                    "published_at": date.today().isoformat(),
                }
            ]
        },
    }
    review_analysis = {
        **base_analysis,
        "score_detail": {
            "evidence": [
                {
                    **base_analysis["score_detail"]["evidence"][0],
                    "title": "Smart Helmet Review",
                    "content_type": "Review",
                }
            ]
        },
    }
    other_analysis = {
        **base_analysis,
        "score_detail": {
            "evidence": [
                {
                    **base_analysis["score_detail"]["evidence"][0],
                    "title": "Random update",
                    "content_type": "Other",
                }
            ]
        },
    }

    review_score = calculate_cooperation_score(profile, review_analysis)
    other_score = calculate_cooperation_score(profile, other_analysis)

    assert review_score["estimated_budget_usd"] > other_score["estimated_budget_usd"]
    assert review_score["budget_factors"]["content_type_multiplier"] == 1.15
    assert other_score["budget_factors"]["content_type_multiplier"] == 0.9

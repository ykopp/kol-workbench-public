from datetime import date

from influencer_marketing_system.layer2_analysis.analyzers.content_quality import analyze_content_quality
from influencer_marketing_system.layer2_analysis.analyzers.content_spread import analyze_content_spread
from influencer_marketing_system.layer2_analysis.analyzers.industry_trend import analyze_industry_trends
from influencer_marketing_system.layer3_outreach.recommendation.scoring import calculate_cooperation_score
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile


def test_missing_content_quality_is_an_explicit_unknown_dimension():
    result = analyze_content_quality(
        CreatorProfile(creator_id="missing_quality", platform="youtube"),
        [],
    )

    assert result["quality_status"] == "unknown"
    assert result["grade"] == "N/A"
    assert all(value is None for value in result["dimensions"].values())


def test_content_trend_uses_published_order_not_collection_order():
    profile = CreatorProfile(creator_id="ordered", platform="youtube", followers=10_000)
    reverse_collected = [
        ContentMetric(published_at="2026-07-03", views=300),
        ContentMetric(published_at="2026-07-02", views=200),
        ContentMetric(published_at="2026-07-01", views=100),
    ]

    result = analyze_content_spread(profile, reverse_collected)

    assert result["view_trend"] == "rising"
    assert result["performance_status"] == "limited"


def test_unknown_dates_do_not_invent_a_content_trend():
    profile = CreatorProfile(creator_id="unknown_dates", platform="youtube", followers=10_000)
    content = [
        ContentMetric(published_at="", views=300),
        ContentMetric(published_at="not a date", views=200),
        ContentMetric(published_at="2026-99-99", views=100),
    ]

    result = analyze_content_spread(profile, content)

    assert result["view_trend"] == "unknown"
    assert result["dimensions"]["view_trend"] is None
    assert result["performance_status"] == "limited"


def test_unknown_followers_use_absolute_views_instead_of_invented_denominator():
    profile = CreatorProfile(creator_id="unknown_followers", platform="instagram", followers=None)
    content = [ContentMetric(views=1_000, likes=20)]

    result = analyze_content_spread(profile, content)

    assert result["dimensions"]["view_performance"] == 35
    assert result["view_score_basis"] == "absolute_views_no_follower_count"


def test_industry_topic_count_does_not_square_repeated_categories():
    trends = analyze_industry_trends(
        [{"content_categories": "smart helmet|smart helmet"}]
    )

    assert trends["topic_distribution"]["smart_helmet"] == 2


def test_missing_instagram_or_tiktok_evidence_is_needs_review_with_no_budget():
    for platform in ("instagram", "tiktok"):
        profile = CreatorProfile(
            creator_id=f"{platform}_no_evidence",
            platform=platform,
            followers=120_000,
            content_categories=["cycling"],
        )
        result = calculate_cooperation_score(
            profile,
            {
                "content_quality_score": 90,
                "content_spread_score": 90,
                "audience_match_score": 90,
                "scoring_confidence": 0.95,
                "score_detail": {
                    "content_count": 3,
                    "evidence": [{"title": "Unlinked content", "views": 100_000}],
                },
            },
        )

        assert result["priority"] not in {"P0", "P1"}
        assert result["review_status"] == "Needs Review"
        assert result["budget_range_usd"] == "Needs Review"
        assert result["score_explanation"]["evidence_backed_performance"]["status"] == "unknown"


def test_recent_high_view_evidence_is_not_downgraded_by_missing_profile_fields():
    profile = CreatorProfile(
        creator_id="high_view_instagram",
        platform="instagram",
        followers=80_000,
        content_categories=[],
    )
    result = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 88,
            "content_spread_score": 94,
            "audience_match_score": 86,
            "scoring_confidence": 0.92,
            "score_detail": {
                "content_count": 1,
                "evidence": [
                    {
                        "title": "High reach commute review",
                        "url": "https://instagram.com/reel/highreach",
                        "views": 180_000,
                        "published_at": date.today().isoformat(),
                    }
                ],
            },
        },
    )

    assert result["priority"] in {"P0", "P1"}
    assert result["review_status"] == "Ready"
    assert result["budget_range_usd"] != "Needs Review"
    assert result["score_explanation"]["evidence_backed_performance"]["status"] == "evidence_backed"

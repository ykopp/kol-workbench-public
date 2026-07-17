"""Decision-boundary checks for KOL evidence and outreach scoring."""

from datetime import date

from influencer_marketing_system.layer2_analysis.analyzers.content_spread import analyze_content_spread
from influencer_marketing_system.layer3_outreach.recommendation.scoring import calculate_cooperation_score
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile


def test_missing_content_metrics_are_reserve_manual_review_not_low_performance():
    profile = CreatorProfile(
        creator_id="instagram-without-metrics",
        name="Unverified Rider",
        platform="instagram",
        followers=95_000,
        content_categories=["cycling", "commute"],
    )

    spread = analyze_content_spread(profile, [])
    recommendation = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 82,
            "content_spread_score": spread["total_score"],
            "audience_match_score": 84,
            "scoring_confidence": spread["scoring_confidence"],
            "score_detail": {"content_count": 0, "evidence": []},
        },
    )

    assert spread["performance_status"] == "unknown"
    assert recommendation["priority"] == "reserve"
    assert recommendation["review_status"] == "Needs Review"
    assert recommendation["budget_range_usd"] == "Needs Review"
    assert recommendation["score_explanation"]["evidence_backed_performance"]["status"] == "unknown"
    assert "missing_content_evidence" in recommendation["data_quality_notes"]


def test_recent_high_view_evidence_remains_ready_when_engagement_fields_are_sparse():
    profile = CreatorProfile(
        creator_id="youtube-high-reach",
        name="High Reach Commuter",
        platform="youtube",
        followers=70_000,
        content_categories=["cycling", "review"],
    )
    evidence = ContentMetric(
        content_id="high-reach-review",
        creator_id=profile.creator_id,
        title="Lumos commuter helmet review",
        url="https://youtube.com/watch?v=high-reach",
        platform="youtube",
        content_type="review",
        published_at=date.today().isoformat(),
        views=180_000,
        likes=None,
        confidence=0.9,
        data_quality_flags=["missing_likes"],
    )
    spread = analyze_content_spread(profile, [evidence])
    recommendation = calculate_cooperation_score(
        profile,
        {
            "content_quality_score": 88,
            "content_spread_score": spread["total_score"],
            "audience_match_score": 86,
            "scoring_confidence": 0.9,
            "data_quality_flags": evidence.data_quality_flags,
            "score_detail": {
                "content_count": 1,
                "evidence": [{
                    "title": evidence.title, "url": evidence.url, "views": evidence.views,
                    "published_at": evidence.published_at, "content_type": evidence.content_type,
                }],
            },
        },
    )

    assert spread["performance_status"] == "limited"
    assert recommendation["review_status"] == "Ready"
    assert recommendation["priority"] in {"P0", "P1"}
    assert recommendation["budget_range_usd"] != "Needs Review"
    assert recommendation["evidence_links"] == [evidence.url]
    assert recommendation["score_explanation"]["evidence_backed_performance"]["status"] == "evidence_backed"

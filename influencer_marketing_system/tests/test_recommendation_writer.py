from influencer_marketing_system.layer3_outreach.pool_manager.recommendation_writer import (
    generate_recommendation_reason,
)
from influencer_marketing_system.shared.models import CreatorProfile


def _score_data():
    return {
        "total_score": 72,
        "priority": "P1",
        "suggested_collab_type": "paid_review",
        "suggested_product": "Ultra",
        "recommended_objective_label": "评测背书",
        "budget_range_usd": "$600-$900",
        "dimensions": {
            "recency": 90,
            "frequency": 70,
            "brand_fit": 82,
            "estimated_roi": 76,
        },
        "evidence": [
            {
                "title": "Smart Helmet Review",
                "url": "https://www.youtube.com/watch?v=review",
                "views": 120_000,
                "likes": 5_200,
                "engagement_rate": 4.3,
                "published_at": "2026-05-01",
            }
        ],
    }


def test_chinese_recommendation_reason_binds_product_and_evidence_metrics():
    profile = CreatorProfile(
        creator_id="creator_1",
        name="Creator One",
        platform="youtube",
        followers=80_000,
        content_categories=["Review", "E-bike"],
    )

    text = generate_recommendation_reason(profile, _score_data(), language="zh")

    assert "**适合产品**：Ultra" in text
    assert "Smart Helmet Review" in text
    assert "https://www.youtube.com/watch?v=review" in text
    assert "120,000 views" in text
    assert "5,200 likes" in text
    assert "ER 4.3%" in text


def test_english_recommendation_reason_includes_evidence_section():
    profile = CreatorProfile(
        creator_id="creator_1",
        name="Creator One",
        platform="youtube",
        followers=80_000,
        content_categories=["Review", "E-bike"],
    )

    text = generate_recommendation_reason(profile, _score_data(), language="en")

    assert "**Best-fit product**: Ultra" in text
    assert "**Evidence**" in text
    assert "Smart Helmet Review" in text
    assert "120,000 views" in text

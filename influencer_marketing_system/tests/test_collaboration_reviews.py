from influencer_marketing_system.shared.collaboration_reviews import (
    CollaborationReviewStore,
    build_quality_pool,
    score_collaboration_review,
)


def _review(*, campaign: str, completed_at: str, risk: bool = False) -> dict:
    return {
        "creator_id": "youtube_city_rider",
        "creator_name": "City Rider",
        "platform": "youtube",
        "profile_url": "https://www.youtube.com/@cityrider",
        "campaign_name": campaign,
        "campaign_objective": "review_authority",
        "product": "Smart helmet",
        "market": "North America",
        "collaboration_type": "paid_review",
        "completed_at": completed_at,
        "cost_usd": 1200,
        "primary_metric_name": "qualified views",
        "primary_metric_actual": 18000,
        "primary_metric_target": 15000,
        "cost_per_result_actual": 0.067,
        "cost_per_result_target": 0.08,
        "content_quality_score": 88,
        "execution_score": 90,
        "brand_fit_score": 85,
        "compliance_risk": risk,
        "evidence_links": ["https://www.youtube.com/watch?v=proof"],
    }


def test_collaboration_score_uses_known_components_without_turning_missing_into_zero():
    scored = score_collaboration_review(
        {
            "creator_id": "creator_one",
            "campaign_name": "Campaign",
            "campaign_objective": "awareness",
            "content_quality_score": 80,
        }
    )

    assert scored["quality_score"] == 80
    assert scored["component_scores"]["outcome"] is None
    assert scored["evidence_confidence"] < 0.5


def test_quality_pool_requires_repeated_success_for_proven_grade():
    one = build_quality_pool([_review(campaign="One", completed_at="2026-01-10")])
    two = build_quality_pool(
        [
            _review(campaign="One", completed_at="2026-01-10"),
            _review(campaign="Two", completed_at="2026-05-10"),
        ]
    )

    assert one[0].grade == "promising"
    assert one[0].collaboration_count == 1
    assert two[0].grade == "proven"
    assert two[0].collaboration_count == 2
    assert two[0].cooldown_until


def test_compliance_risk_excludes_high_scoring_creator():
    [member] = build_quality_pool(
        [
            _review(campaign="One", completed_at="2026-01-10"),
            _review(campaign="Two", completed_at="2026-05-10", risk=True),
        ]
    )

    assert member.quality_score >= 75
    assert member.grade == "excluded"
    assert member.exclusion_reason == "compliance_risk"


def test_collaboration_store_persists_reviews_and_derived_pool(tmp_path):
    store = CollaborationReviewStore(tmp_path)
    store.upsert_review(_review(campaign="One", completed_at="2026-01-10"))
    store.upsert_review(_review(campaign="Two", completed_at="2026-05-10"))

    assert len(store.load_reviews()) == 2
    [member] = store.load_quality_pool()
    assert member.grade == "proven"
    assert store.reviews_path.exists()
    assert store.pool_path.exists()
    assert not store.lock_path.exists()

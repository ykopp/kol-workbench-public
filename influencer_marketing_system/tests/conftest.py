"""Shared test fixtures for Influencer Marketing System tests."""

import pytest
from pathlib import Path
from datetime import date

from influencer_marketing_system.shared.models import (
    CreatorProfile,
    ContentMetric,
    AnalysisResult,
    OutreachCandidate,
)


@pytest.fixture
def sample_creator() -> CreatorProfile:
    return CreatorProfile(
        creator_id="test_001",
        name="Test Creator",
        handle="@testcreator",
        platform="youtube",
        profile_url="https://www.youtube.com/@testcreator",
        followers=50000,
        total_posts=120,
        market="North America",
        content_categories=["Review", "Commuter lifestyle"],
        bio="Bike gear reviewer",
        contact_info="test@example.com",
        is_brand_collab=False,
        brand_relationship="none",
        collab_brand_list=["Lumos"],
        collected_at="2026-06-10T00:00:00",
        source="youtube_scrapling",
        confidence=0.85,
        observed_or_inferred="Observed",
    )


@pytest.fixture
def sample_metrics() -> list[ContentMetric]:
    return [
        ContentMetric(
            content_id="vid_001",
            creator_id="test_001",
            title="Lumos Ultra Review",
            url="https://www.youtube.com/watch?v=abc123",
            platform="youtube",
            content_type="Review",
            published_at="2026-06-01",
            views=25000,
            likes=1200,
            comments=85,
            shares=45,
            engagement_rate=4.8,
            video_duration_sec=480,
            hashtags=["lumos", "smarthelmet"],
            mentioned_brands=["Lumos"],
            collected_at="2026-06-10T00:00:00",
            confidence=0.90,
        )
    ]


@pytest.fixture
def sample_analysis() -> AnalysisResult:
    return AnalysisResult(
        creator_id="test_001",
        analyzed_at="2026-06-10",
        content_quality_score=82.0,
        content_quality_notes="Professional review with structured format",
        audience_match_score=78.0,
        audience_overlap_pct=12.5,
        audience_match_notes="Good match for urban commuter audience",
        spread_effect_score=75.0,
        avg_views=25000,
        avg_engagement_rate=4.8,
        view_trend="rising",
        spread_notes="Consistent growth over last 3 months",
        competitor_positioning="Direct competitor mention",
        competitor_kol_layer="B",
        share_of_voice_pct=3.2,
        brand_fit_score=80.0,
        cooperation_potential="high",
        recommended_collab_type="product_seeding",
    )


@pytest.fixture
def sample_candidate() -> OutreachCandidate:
    return OutreachCandidate(
        creator_id="test_001",
        name="Test Creator",
        platform="youtube",
        profile_url="https://www.youtube.com/@testcreator",
        cooperation_score=78.5,
        recency_score=85.0,
        frequency_score=70.0,
        brand_fit_score=80.0,
        estimated_roi_score=75.0,
        priority="P0",
        recommendation_reason="High engagement rate and direct competitor mention",
        suggested_collab_type="product_seeding",
        suggested_product="Ultra",
        estimated_budget_usd=1500,
        contact_method="YT DM",
        outreach_status="candidate",
        notes="Priority outreach this week",
        updated_at="2026-06-10T00:00:00",
    )

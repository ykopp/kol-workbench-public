import pytest

from influencer_marketing_system.layer1_collection.lookalike_discovery import (
    SimilaritySearchStore,
    detect_seed_platform,
    extract_seed_topics,
    run_lookalike_search,
)
from influencer_marketing_system.layer3_outreach.recommendation.similarity import (
    calculate_creator_similarity,
    calculate_creator_similarity_detail,
)
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile


def _seed() -> CreatorProfile:
    return CreatorProfile(
        creator_id="youtube_seed",
        name="Urban Rider Lab",
        handle="@urbanriderlab",
        platform="youtube",
        profile_url="https://www.youtube.com/@urbanriderlab",
        followers=50000,
        market="North America",
        content_categories=["Review", "Commuter lifestyle"],
        bio="Independent cycling creator reviewing smart helmets and e-bike safety gear.",
        account_type="creator",
        kol_eligibility="eligible",
        confidence=0.9,
    )


def test_detect_seed_platform_rejects_unsupported_hosts():
    assert detect_seed_platform("https://www.youtube.com/@creator") == "youtube"
    assert detect_seed_platform("https://www.instagram.com/creator/") == "instagram"
    assert detect_seed_platform("https://www.tiktok.com/@creator") == "tiktok"
    with pytest.raises(ValueError, match="channel profile"):
        detect_seed_platform("https://www.youtube.com/watch?v=video")
    with pytest.raises(ValueError, match="not a video"):
        detect_seed_platform("https://www.tiktok.com/@creator/video/123")
    with pytest.raises(ValueError):
        detect_seed_platform("https://example.com/creator")


def test_seed_topics_prefer_user_direction_and_can_fall_back_to_public_content():
    seed = _seed()
    metrics = [
        ContentMetric(title="Smart helmet commuter review", content_type="Review"),
        ContentMetric(title="E-bike safety test", content_type="Review"),
    ]

    assert extract_seed_topics(seed, metrics, user_topics="urban commuting, road safety") == [
        "urban commuting",
        "road safety",
    ]
    inferred = extract_seed_topics(seed, metrics)
    assert "Review" in inferred
    assert inferred


def test_missing_similarity_evidence_does_not_create_neutral_score():
    blank = CreatorProfile(creator_id="blank")
    detail = calculate_creator_similarity_detail(blank, CreatorProfile(creator_id="other"))

    assert calculate_creator_similarity(blank, CreatorProfile(creator_id="other")) == 0
    assert detail["similarity_score"] == 0
    assert detail["evidence_coverage"] == 0
    assert set(detail["unknown_dimensions"]) == {
        "content_categories",
        "bio_topics",
        "platform",
        "market",
        "follower_scale",
    }


def test_lookalike_search_generates_new_ranked_candidates_and_relation_record(tmp_path):
    data_root = tmp_path / "data"
    result = run_lookalike_search(
        seed_profile=_seed(),
        target_platform="youtube",
        market="North America",
        user_topics="smart helmet, urban cycling",
        max_results=5,
        data_root=data_root,
        search_results=[
            {
                "title": "Smart helmet urban cycling review",
                "snippet": "Independent cycling creator and product reviewer.",
                "url": "https://www.youtube.com/watch?v=lookalike-one",
                "creator": "City Mobility Reviews",
                "creator_url": "https://www.youtube.com/@citymobilityreviews",
                "query": "smart helmet creator",
            },
            {
                "title": "Smart helmet retail stock",
                "snippet": "Visit our bike store and service department.",
                "url": "https://www.youtube.com/watch?v=retailer",
                "creator": "Downtown Bicycle Shop",
                "creator_url": "https://www.youtube.com/@downtownbicycleshop",
                "query": "smart helmet creator",
            },
        ],
        persist_candidates=True,
    )

    assert len(result.rows) == 1
    row = result.rows[0]
    assert row["name"] == "City Mobility Reviews"
    assert row["creator_id"] == "youtube_citymobilityreviews"
    assert row["similarity_score"] > 0
    assert row["replacement_score"] > 0
    assert row["replacement_basis"] == "similarity_proxy_only"
    assert row["similarity_confidence"] > 0
    assert result.excluded_rows[0]["account_type"] == "ibd_retailer"
    assert (data_root / "processed" / "discovery_candidates.tsv").exists()
    [run] = SimilaritySearchStore(data_root).recent()
    assert run["seed"]["creator_id"] == "youtube_seed"
    assert run["results"][0]["creator_id"] == "youtube_citymobilityreviews"
    assert run["results"][0]["replacement_basis"] == "similarity_proxy_only"
    assert "contact_info" not in run["seed"]


def test_lookalike_search_excludes_seed_and_cooldown_creator_ids(tmp_path):
    result = run_lookalike_search(
        seed_profile=_seed(),
        target_platform="youtube",
        market="North America",
        user_topics="urban cycling",
        max_results=5,
        data_root=tmp_path / "data",
        search_results=[
            {
                "title": "Urban cycling review",
                "snippet": "Independent cycling creator.",
                "url": "https://www.youtube.com/watch?v=seed",
                "creator": "Urban Rider Lab",
                "creator_url": "https://www.youtube.com/@urbanriderlab",
                "query": "urban cycling",
            },
            {
                "title": "Urban cycling product review",
                "snippet": "Independent cycling creator.",
                "url": "https://www.youtube.com/watch?v=cooldown",
                "creator": "Cooldown Rider",
                "creator_url": "https://www.youtube.com/@cooldownrider",
                "query": "urban cycling",
            },
        ],
        persist_candidates=False,
        excluded_creator_ids={"youtube_cooldownrider"},
    )

    assert result.rows == []

from influencer_marketing_system.layer3_outreach.pool_manager.dedup import deduplicate
from influencer_marketing_system.layer3_outreach.pool_manager.dedup import normalize_for_dedup
from influencer_marketing_system.layer3_outreach.pool_manager.dedup import normalize_profile_url
from influencer_marketing_system.shared.models import CreatorProfile


def test_normalize_for_dedup_compacts_handle_and_name_punctuation():
    with_url = CreatorProfile(
        creator_id="a",
        name="Slow Commute Club",
        platform="youtube",
        profile_url="https://www.youtube.com/@slow_commute_club",
        followers=11_500,
    )
    name_only = CreatorProfile(
        creator_id="b",
        name="Slow Commute Club",
        platform="youtube",
        followers=25_000,
    )

    assert normalize_for_dedup(with_url) == normalize_for_dedup(name_only)


def test_deduplicate_keeps_higher_follower_record_for_same_creator_name():
    profiles = [
        CreatorProfile(
            creator_id="a",
            name="Slow Commute Club",
            platform="youtube",
            profile_url="https://www.youtube.com/@slow_commute_club",
            followers=11_500,
        ),
        CreatorProfile(
            creator_id="b",
            name="Slow Commute Club",
            platform="youtube",
            followers=25_000,
        ),
    ]

    unique, removed = deduplicate(profiles, strict=True)

    assert len(unique) == 1
    assert unique[0].followers == 25_000
    assert removed


def test_youtube_channel_urls_normalize_across_scheme_and_subpages():
    assert normalize_profile_url("youtube.com/channel/UC123/videos") == (
        "https://youtube.com/channel/uc123"
    )
    assert normalize_profile_url("https://www.youtube.com/channel/UC123/about") == (
        "https://youtube.com/channel/uc123"
    )


def test_deduplicate_preserves_l2_identity_and_merges_stronger_metrics():
    profiles = [
        CreatorProfile(
            creator_id="evidence_id",
            name="Evidence Creator",
            handle="creator",
            platform="youtube",
            profile_url="https://youtube.com/@creator",
            followers=10_000,
            content_categories=["Cycling"],
        ),
        CreatorProfile(
            creator_id="unlinked_id",
            name="Creator",
            handle="creator",
            platform="youtube",
            profile_url="https://www.youtube.com/@creator/videos",
            followers=25_000,
            content_categories=["Reviews"],
        ),
    ]

    unique, _ = deduplicate(
        profiles,
        strict=True,
        preferred_creator_ids={"evidence_id"},
    )

    assert unique[0].creator_id == "evidence_id"
    assert unique[0].followers == 25_000
    assert set(unique[0].content_categories) == {"Cycling", "Reviews"}

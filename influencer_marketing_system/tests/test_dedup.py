from influencer_marketing_system.layer3_outreach.pool_manager.dedup import deduplicate
from influencer_marketing_system.layer3_outreach.pool_manager.dedup import normalize_for_dedup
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

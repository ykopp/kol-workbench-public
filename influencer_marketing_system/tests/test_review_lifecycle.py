import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.utils import write_tsv


def _candidate(creator_id: str) -> dict:
    return {
        "creator_id": creator_id,
        "name": creator_id.replace("_", " ").title(),
        "handle": creator_id,
        "platform": "youtube",
        "profile_url": f"https://youtube.com/@{creator_id}",
        "followers": 12000,
        "evidence_links": [f"https://youtube.com/watch?v={creator_id}"],
    }


def test_legacy_discovery_rows_migrate_to_pending_on_read(tmp_path):
    path = tmp_path / "processed" / "discovery_candidates.tsv"
    write_tsv(path, [_candidate("legacy_creator")])

    row = DataStore(data_root=tmp_path).load_discovery_candidates()[0]

    assert row["review_status"] == "pending"
    assert row["needs_review"] is True
    assert row["review_reason"] == ""
    assert row["reviewer"] == ""
    assert row["reviewed_at"] == ""


def test_review_batch_keeps_nonapproved_auditable_and_promotes_only_approved(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_creator_profiles(
        [CreatorProfile(creator_id="existing", name="Existing", platform="youtube")]
    )
    store.save_discovery_candidates(
        [
            _candidate("approve_one"),
            _candidate("approve_two"),
            _candidate("needs_more"),
            _candidate("reject_me"),
        ]
    )
    reviewed_at = "2026-07-22T10:30:00+08:00"

    assert store.review_discovery_candidates(
        ["needs_more"],
        "needs_evidence",
        reason="Missing recent post metrics",
        reviewer="KOL team",
        reviewed_at=reviewed_at,
    ) == 1
    assert store.review_discovery_candidate(
        "reject_me",
        "rejected",
        reason="Retailer account, not an individual creator",
        reviewer="KOL team",
        reviewed_at=reviewed_at,
    ) is True
    assert store.review_discovery_candidates(
        ["approve_one", "approve_two"],
        "approved",
        reason="Identity and evidence verified",
        reviewer="KOL team",
        reviewed_at=reviewed_at,
    ) == 2

    discovery = {row["creator_id"]: row for row in store.load_discovery_candidates()}
    assert set(discovery) == {"needs_more", "reject_me"}
    assert discovery["needs_more"]["review_status"] == "needs_evidence"
    assert discovery["needs_more"]["needs_review"] is True
    assert discovery["reject_me"]["review_status"] == "rejected"
    assert discovery["reject_me"]["needs_review"] is False
    assert discovery["reject_me"]["review_reason"].startswith("Retailer")
    assert discovery["reject_me"]["reviewer"] == "KOL team"
    assert discovery["reject_me"]["reviewed_at"] == reviewed_at

    profiles = {profile.creator_id for profile in store.load_creator_profiles()}
    assert profiles == {"existing", "approve_one", "approve_two"}
    history = {row["creator_id"]: row for row in store.load_historical_library()}
    assert set(history) == {"approve_one", "approve_two"}
    assert all(row["review_status"] == "approved" for row in history.values())
    assert all(row["review_reason"] == "Identity and evidence verified" for row in history.values())

    events = store.load_discovery_review_events()
    assert [(row["creator_id"], row["status"]) for row in events] == [
        ("needs_more", "needs_evidence"),
        ("reject_me", "rejected"),
        ("approve_one", "approved"),
        ("approve_two", "approved"),
    ]


def test_rejected_candidate_is_removed_from_scoring_input_if_legacy_data_leaked(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_creator_profiles(
        [
            CreatorProfile(
                creator_id="legacy_alias",
                name="Leaked",
                platform="instagram",
                profile_url="https://youtube.com/@leaked",
            )
        ]
    )
    store.save_discovery_candidates(
        [{**_candidate("leaked"), "platform": "instagram"}]
    )

    assert store.review_discovery_candidate("leaked", "rejected") is True

    assert store.load_creator_profiles() == []
    assert store.load_discovery_candidates()[0]["review_status"] == "rejected"


def test_review_api_validates_status_and_preserves_promote_compatibility(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_discovery_candidates([_candidate("creator_one")])

    with pytest.raises(ValueError, match="Unsupported discovery review status"):
        store.review_discovery_candidate("creator_one", "maybe")
    assert store.review_discovery_candidate("missing", "approved") is False
    assert store.promote_discovery_candidates(
        ["creator_one"], reviewer="team", reason="Legacy shortcut"
    ) == 1
    assert store.load_historical_library()[0]["review_reason"] == "Legacy shortcut"


def test_concurrent_review_sessions_do_not_lose_candidates_or_events(tmp_path):
    creator_ids = [f"parallel_{index}" for index in range(8)]
    DataStore(data_root=tmp_path).save_discovery_candidates(
        [_candidate(creator_id) for creator_id in creator_ids]
    )
    barrier = Barrier(len(creator_ids))

    def approve(creator_id: str) -> int:
        store = DataStore(data_root=tmp_path)
        barrier.wait()
        return store.review_discovery_candidates(
            [creator_id],
            "approved",
            reason="Concurrent review test",
            reviewer="parallel-test",
        )

    with ThreadPoolExecutor(max_workers=len(creator_ids)) as executor:
        results = list(executor.map(approve, creator_ids))

    store = DataStore(data_root=tmp_path)
    assert results == [1] * len(creator_ids)
    assert store.load_discovery_candidates() == []
    assert {profile.creator_id for profile in store.load_creator_profiles()} == set(creator_ids)
    assert {row["creator_id"] for row in store.load_historical_library()} == set(creator_ids)
    assert len(store.load_discovery_review_events()) == len(creator_ids)
    assert not store.review_lock_path.exists()

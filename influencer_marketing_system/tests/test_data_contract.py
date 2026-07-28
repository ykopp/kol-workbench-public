from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile, OutreachCandidate
from influencer_marketing_system.shared.utils import write_json


def test_analysis_document_and_rows_are_compatible(tmp_path):
    store = DataStore(data_root=tmp_path)
    document = {
        "analyzed_at": "2026-06-11T00:00:00",
        "creator_results": [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "content_quality_score": 70,
                "content_spread_score": 65,
                "audience_match_score": 80,
                "skill_score": 60,
                "composite_score": 69.25,
                "score_detail": {"evidence": []},
            }
        ],
    }
    store.save_analysis_results(document)

    loaded_document = store.load_analysis_document()
    loaded_rows = store.load_analysis_results()

    assert loaded_document["creator_results"][0]["content_quality_score"] == 70
    assert loaded_rows[0]["composite_score"] == 69.25


def test_legacy_analysis_list_is_wrapped(tmp_path):
    store = DataStore(data_root=tmp_path)
    path = tmp_path / "processed" / "analysis_results.json"
    write_json(path, [{"creator_id": "legacy_1", "composite_score": 42}])

    assert store.load_analysis_document()["creator_results"][0]["creator_id"] == "legacy_1"


def test_datastore_candidate_db_methods_use_canonical_workflow(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.upsert_candidate(
        OutreachCandidate(
            creator_id="creator_1",
            name="Creator One",
            platform="youtube",
            profile_url="https://www.youtube.com/@creatorone",
            cooperation_score=72,
            priority="P1",
            outreach_status="candidate",
            campaign_objective="awareness",
            next_action="validate evidence",
        )
    )

    assert store.update_candidate_status("creator_1", "active") is False
    assert store.update_candidate_status("creator_1", "contacted") is True

    rows = store.query_candidates(status="contacted")
    assert len(rows) == 1
    assert rows[0].creator_id == "creator_1"
    assert rows[0].campaign_objective == "awareness"
    assert rows[0].next_action == "validate evidence"

    conn = store.init_candidate_db()
    columns = {row[1] for row in conn.execute("PRAGMA table_info(candidates)").fetchall()}
    conn.close()
    assert {"objective_scores", "evidence_links", "campaign_objective", "next_action"} <= columns


def test_promote_discovery_candidates_bridges_into_l2_l3_profile_input(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_creator_profiles(
        [CreatorProfile(creator_id="existing", name="Existing", platform="youtube")]
    )
    store.save_discovery_candidates(
        [
            {
                "creator_id": "youtube_new_creator",
                "name": "New Creator",
                "handle": "newcreator",
                "platform": "youtube",
                "profile_url": "https://youtube.com/@newcreator",
                "followers": 25000,
                "kol_eligibility": "eligible",
                "needs_review": True,
                "evidence_links": ["https://youtube.com/watch?v=evidence"],
            },
            {
                "creator_id": "youtube_later",
                "name": "Review Later",
                "platform": "youtube",
            },
        ]
    )

    assert store.promote_discovery_candidates(["youtube_new_creator"]) == 1

    profiles = {profile.creator_id: profile for profile in store.load_creator_profiles()}
    assert set(profiles) == {"existing", "youtube_new_creator"}
    assert profiles["youtube_new_creator"].followers == 25000
    assert [row["creator_id"] for row in store.load_discovery_candidates()] == ["youtube_later"]
    history = {row["creator_id"]: row for row in store.load_historical_library()}
    assert history["youtube_new_creator"]["review_status"] == "approved"
    assert history["youtube_new_creator"]["needs_review"] is False
    assert history["youtube_new_creator"]["reviewed_at"]

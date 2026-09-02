import sqlite3

from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB


def _candidate(**overrides):
    data = {
        "creator_id": "creator_1",
        "name": "Creator One",
        "platform": "youtube",
        "profile_url": "https://www.youtube.com/@creatorone",
        "cooperation_score": 70,
        "priority": "P1",
        "campaign_objective": "awareness",
        "next_action": "validate evidence and contact",
        "outreach_status": "candidate",
    }
    data.update(overrides)
    return data


def test_invalid_status_transition_returns_false(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate())

    assert db.update_status("creator_1", "active") is False
    assert db.get("creator_1")["outreach_status"] == "candidate"


def test_status_history_records_transition_notes(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate())

    assert db.update_status("creator_1", "contacted", "sent first DM") is True

    history = db.history("creator_1")
    assert history == [
        {
            "creator_id": "creator_1",
            "old_status": "candidate",
            "new_status": "contacted",
            "notes": "sent first DM",
            "changed_at": history[0]["changed_at"],
        }
    ]


def test_status_transition_does_not_overwrite_campaign_notes(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate(notes="Do not contact before legal approval"))

    assert db.update_status("creator_1", "contacted", "sent first DM") is True

    assert db.get("creator_1")["notes"] == "Do not contact before legal approval"
    assert db.history("creator_1")[0]["notes"] == "sent first DM"


def test_unknown_statuses_are_normalized_and_invalid_transitions_fail(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate(outreach_status="legacy_unknown"))

    assert db.get("creator_1")["outreach_status"] == "candidate"
    assert db.update_status("creator_1", "not_a_real_status") is False


def test_upsert_preserves_user_operational_fields(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate())

    assert db.update_status("creator_1", "contacted") is True
    conn_candidate = db.get("creator_1")
    db.upsert(
        _candidate(
            cooperation_score=82,
            campaign_objective="conversion",
            next_action="hold for batch review",
            outreach_status="candidate",
        )
    )

    updated = db.get("creator_1")
    assert updated["cooperation_score"] == 82
    assert updated["outreach_status"] == "contacted"
    assert updated["campaign_objective"] == conn_candidate["campaign_objective"]
    assert updated["next_action"] == conn_candidate["next_action"]


def test_upsert_refreshes_identity_and_decodes_structured_fields(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(
        _candidate(
            name="Old Name",
            profile_url="https://www.youtube.com/@old",
            objective_scores={"awareness": 72},
            evidence_links=["https://www.youtube.com/watch?v=evidence"],
            score_detail={"performance_status": "known"},
        )
    )
    db.upsert(
        _candidate(
            name="Corrected Name",
            profile_url="https://www.youtube.com/@corrected",
            objective_scores={"awareness": 88},
            evidence_links=["https://www.youtube.com/watch?v=new"],
            score_detail={"performance_status": "known_recent"},
        )
    )

    row = db.get("creator_1")
    assert row["name"] == "Corrected Name"
    assert row["profile_url"] == "https://www.youtube.com/@corrected"
    assert row["objective_scores"] == {"awareness": 88}
    assert row["evidence_links"] == ["https://www.youtube.com/watch?v=new"]
    assert row["score_detail"] == {"performance_status": "known_recent"}
    assert db.query(limit=1)[0]["objective_scores"] == {"awareness": 88}


def test_update_operations_updates_only_allowed_campaign_fields(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate())

    ok = db.update_operations(
        "creator_1",
        {
            "owner": "LC",
            "campaign_name": "North America Reviews",
            "campaign_objective": "review_authority",
            "quoted_price_usd": 650,
            "next_action": "send brief",
            "review_metrics": "views, code redemptions",
            "notes": "prefers email",
            "priority": "P0",
        },
    )

    updated = db.get("creator_1")
    assert ok is True
    assert updated["owner"] == "LC"
    assert updated["campaign_name"] == "North America Reviews"
    assert updated["campaign_objective"] == "review_authority"
    assert updated["quoted_price_usd"] == 650
    assert updated["next_action"] == "send brief"
    assert updated["review_metrics"] == "views, code redemptions"
    assert updated["notes"] == "prefers email"
    assert updated["priority"] == "P1"


def test_update_operations_can_clear_optional_quote(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate(quoted_price_usd=500))

    assert db.update_operations("creator_1", {"quoted_price_usd": ""}) is True

    assert db.get("creator_1")["quoted_price_usd"] is None


def test_remove_stale_candidates_only_removes_unworked_candidates(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate(creator_id="current", name="Current"))
    db.upsert(_candidate(creator_id="stale_candidate", name="Stale Candidate"))
    db.upsert(_candidate(creator_id="stale_contacted", name="Stale Contacted"))
    assert db.update_status("stale_contacted", "contacted", "already contacted") is True

    removed = db.remove_stale_candidates(["current"], removable_statuses=["candidate"])

    assert removed == 1
    assert db.get("current") is not None
    assert db.get("stale_candidate") is None
    assert db.get("stale_contacted")["outreach_status"] == "contacted"


def test_remove_stale_candidate_deletes_history_before_parent(tmp_path):
    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(_candidate(creator_id="stale", name="Stale"))
    with sqlite3.connect(db.db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "INSERT INTO status_history (creator_id, old_status, new_status) VALUES (?, ?, ?)",
            ("stale", "candidate", "candidate"),
        )

    assert db.remove_stale_candidates([], removable_statuses=["candidate"]) == 1
    assert db.get("stale") is None
    assert db.history("stale") == []


def test_candidate_db_migrates_minimal_legacy_schema(tmp_path):
    db_path = tmp_path / "legacy_candidates.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE candidates (creator_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    conn.commit()
    conn.close()

    db = CandidateDB(db_path=db_path)
    db.upsert(
        _candidate(
            objective_scores={"awareness": 88},
            recommended_objective="awareness",
            scoring_confidence=0.72,
            evidence_links=["https://example.com/evidence"],
            score_detail={"recency_status": "known_recent"},
        )
    )
    assert db.update_operations("creator_1", {"owner": "LC", "quoted_price_usd": 750}) is True

    row = db.get("creator_1")
    assert row["platform"] == "youtube"
    assert row["recommended_objective"] == "awareness"
    assert row["owner"] == "LC"
    assert row["quoted_price_usd"] == 750
    assert db.query(limit=1)[0]["creator_id"] == "creator_1"


def test_candidate_db_migrates_legacy_status_history_without_notes(tmp_path):
    db_path = tmp_path / "legacy_history.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE candidates (creator_id TEXT PRIMARY KEY, name TEXT NOT NULL)")
    conn.execute(
        "CREATE TABLE status_history (id INTEGER PRIMARY KEY AUTOINCREMENT, creator_id TEXT NOT NULL, old_status TEXT, new_status TEXT)"
    )
    conn.commit()
    conn.close()

    db = CandidateDB(db_path=db_path)
    db.upsert(_candidate())
    assert db.update_status("creator_1", "contacted", "migrated table note") is True

    history = db.history("creator_1")[0]
    assert history["notes"] == "migrated table note"
    assert history["changed_at"]

import json

from influencer_marketing_system.shared.data_store import DataStore


def test_legacy_evidence_links_are_persisted_as_structured_unknown_safe_records(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_discovery_candidates(
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "instagram",
                "evidence_links": ["https://instagram.com/p/example"],
            }
        ]
    )

    rows = store.load_evidence_records("creator_1")

    assert len(rows) == 1
    assert rows[0]["url"] == "https://instagram.com/p/example"
    assert rows[0]["platform"] == "instagram"
    assert rows[0]["source"] == "legacy_evidence_links"
    assert rows[0]["status"] == "unverified"
    assert rows[0]["views"] is None
    assert rows[0]["likes"] is None
    assert rows[0]["published_at"] is None
    assert rows[0]["confidence"] is None
    assert (tmp_path / "processed" / "evidence_records.jsonl").exists()


def test_structured_evidence_round_trip_refreshes_metrics_without_duplicate_url(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_discovery_candidates(
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "evidence_links": ["https://youtube.com/watch?v=abc"],
                "evidence_records": [
                    {
                        "url": "https://youtube.com/watch?v=abc",
                        "title": "Helmet field test",
                        "views": "12,500",
                        "likes": 640,
                        "engagement_rate": "5.12",
                        "published_at": "2026-07-01",
                        "source": "public_web",
                        "confidence": "0.82",
                        "captured_at": "2026-07-22T09:00:00+00:00",
                        "status": "verified",
                    }
                ],
            }
        ]
    )

    rows = store.load_evidence_records("creator_1")

    assert len(rows) == 1
    row = rows[0]
    assert row["title"] == "Helmet field test"
    assert row["views"] == 12500
    assert row["likes"] == 640
    assert row["engagement_rate"] == 5.12
    assert row["published_at"] == "2026-07-01"
    assert row["source"] == "public_web"
    assert row["confidence"] == 0.82
    assert row["status"] == "verified"

    discovery_text = (tmp_path / "processed" / "discovery_candidates.tsv").read_text()
    assert "evidence_records" not in discovery_text


def test_evidence_upsert_accepts_partial_records_and_filters_status(tmp_path):
    store = DataStore(data_root=tmp_path)

    assert store.upsert_evidence_records(
        [
            {
                "creator_id": "creator_1",
                "url": "https://tiktok.com/@creator/video/1",
                "platform": "tiktok",
                "status": "verified",
            },
            {
                "creator_id": "creator_2",
                "url": "https://youtube.com/watch?v=2",
                "status": "not-a-real-status",
            },
        ]
    ) == 2

    verified = store.load_evidence_records(status="verified", include_legacy=False)
    unverified = store.load_evidence_records(status="unverified", include_legacy=False)
    assert [row["creator_id"] for row in verified] == ["creator_1"]
    assert [row["creator_id"] for row in unverified] == ["creator_2"]
    assert unverified[0]["views"] is None
    assert unverified[0]["published_at"] is None

    raw = [json.loads(line) for line in store.evidence_path.read_text().splitlines()]
    assert all("captured_at" in row and row["captured_at"] for row in raw)


from datetime import datetime, timezone

from influencer_marketing_system.shared.kol_search_store import (
    KOLSearchStore,
    merge_dedupe_kol_records,
    read_kol_records,
    validate_link,
    write_kol_records,
)


def test_historical_library_and_discovery_candidates_are_separate(tmp_path):
    store = KOLSearchStore(data_root=tmp_path)

    historical = store.upsert_historical_records(
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "profile_url": "https://www.youtube.com/@creatorone",
            }
        ],
        source_pool="manual_import",
        source_file="legacy.tsv",
    )
    candidates = store.upsert_discovery_candidates(
        [
            {
                "creator_id": "creator_2",
                "name": "Creator Two",
                "platform": "instagram",
                "profile_url": "https://www.instagram.com/creatortwo/",
            }
        ],
        source_pool="live_discovery",
        source_query="bike helmet reviewer",
        needs_review=True,
    )

    assert historical[0]["creator_id"] == "creator_1"
    assert candidates[0]["creator_id"] == "creator_2"
    assert store.load_historical_library()[0]["source_file"] == ["legacy.tsv"]
    assert store.load_discovery_candidates()[0]["source_query"] == ["bike helmet reviewer"]
    assert store.load_historical_library()[0]["creator_id"] == "creator_1"


def test_merge_dedupe_preserves_existing_fields_and_accumulates_metadata():
    rows = merge_dedupe_kol_records(
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "profile_url": "https://www.youtube.com/@CreatorOne?utm_source=x",
                "followers": 1000,
                "source_pool": ["historical"],
                "evidence_links": ["https://example.com/a"],
            },
            {
                "creator_id": "",
                "name": "Creator One",
                "platform": "youtube",
                "profile_url": "https://www.youtube.com/@creatorone/",
                "followers": 2000,
                "source_pool": "discovery",
                "source_query": "urban cyclist",
                "evidence_links": ["https://example.com/a", "https://example.com/b"],
                "needs_review": "true",
            },
        ]
    )

    assert len(rows) == 1
    row = rows[0]
    assert row["creator_id"] == "creator_1"
    assert row["followers"] == 1000
    assert row["source_pool"] == ["historical", "discovery"]
    assert row["source_query"] == ["urban cyclist"]
    assert row["evidence_links"] == ["https://example.com/a", "https://example.com/b"]
    assert row["needs_review"] is True


def test_merge_dedupe_refreshes_targeting_snapshot():
    rows = merge_dedupe_kol_records(
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "target_match_status": "matched",
                "target_match_score": 100.0,
                "targeting_summary": "creator_type=reviewer",
            },
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "target_match_status": "not_requested",
                "target_match_score": "",
                "targeting_summary": "",
            },
        ]
    )

    assert rows[0]["target_match_status"] == "not_requested"
    assert rows[0]["target_match_score"] == ""
    assert rows[0]["targeting_summary"] == ""


def test_merge_dedupe_matches_platform_name_when_ids_and_urls_are_missing():
    rows = merge_dedupe_kol_records(
        [
            {"name": "City Rider", "platform": "instagram", "bio": "old"},
            {"name": "City-Rider", "platform": "instagram", "contact_info": "dm"},
            {"name": "City Rider", "platform": "youtube", "bio": "different platform"},
        ]
    )

    assert len(rows) == 2
    instagram = [row for row in rows if row["platform"] == "instagram"][0]
    assert instagram["bio"] == "old"
    assert instagram["contact_info"] == "dm"


def test_kol_records_round_trip_as_tsv_with_list_fields(tmp_path):
    path = tmp_path / "historical.tsv"

    write_kol_records(
        path,
        [
            {
                "creator_id": "creator_1",
                "name": "Creator One",
                "platform": "youtube",
                "source_pool": ["historical", "manual"],
                "evidence_links": ["https://example.com/a", "https://example.com/b"],
                "needs_review": True,
            }
        ],
    )

    loaded = read_kol_records(path)
    assert loaded[0]["source_pool"] == ["historical", "manual"]
    assert loaded[0]["evidence_links"] == ["https://example.com/a", "https://example.com/b"]
    assert loaded[0]["needs_review"] is True


def test_source_query_with_commas_round_trips_as_one_list_value(tmp_path):
    path = tmp_path / "discovery.tsv"
    source_query = (
        "team_quick_search:market=North America;"
        "topic=smart bike helmet, urban cycling, e-bike safety;targeting=none"
    )

    write_kol_records(
        path,
        [{"creator_id": "creator_1", "platform": "youtube", "source_query": [source_query]}],
    )

    assert read_kol_records(path)[0]["source_query"] == [source_query]


class FakeResponse:
    def __init__(self, status_code, url):
        self.status_code = status_code
        self.url = url


def fixed_now():
    return datetime(2026, 6, 24, 12, 0, tzinfo=timezone.utc)


def test_validate_link_uses_injected_request_for_ok_and_redirected():
    ok = validate_link(
        "https://example.com/profile",
        request_fn=lambda url, **kwargs: FakeResponse(200, url),
        now_fn=fixed_now,
    )
    redirected = validate_link(
        "https://example.com/old",
        request_fn=lambda url, **kwargs: FakeResponse(200, "https://example.com/new"),
        now_fn=fixed_now,
    )

    assert ok == {
        "url": "https://example.com/profile",
        "status": "ok",
        "final_url": "https://example.com/profile",
        "http_status": 200,
        "checked_at": "2026-06-24T12:00:00+00:00",
    }
    assert redirected["status"] == "redirected"
    assert redirected["final_url"] == "https://example.com/new"


def test_validate_link_classifies_missing_not_found_and_blocked():
    missing = validate_link("", now_fn=fixed_now)
    not_found = validate_link(
        "https://example.com/missing",
        request_fn=lambda url, **kwargs: FakeResponse(404, url),
        now_fn=fixed_now,
    )

    def blocked_request(url, **kwargs):
        raise TimeoutError("timed out")

    blocked = validate_link("https://example.com/private", request_fn=blocked_request, now_fn=fixed_now)

    assert missing["status"] == "missing"
    assert not_found["status"] == "not_found"
    assert not_found["http_status"] == 404
    assert blocked["status"] == "blocked_or_unknown"
    assert blocked["http_status"] is None

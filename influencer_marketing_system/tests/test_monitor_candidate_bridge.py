import json

from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.monitor_candidate_bridge import (
    bridge_monitor_mentions,
    convert_monitor_mention,
    convert_monitor_mentions,
)


def creator_mention(**overrides):
    mention = {
        "run_id": "monitor-run-42",
        "source": "youtube",
        "platform": "youtube",
        "query": "smart helmet review",
        "source_url": "https://www.youtube.com/watch?v=abc123&utm_source=monitor",
        "title": "I tested a smart bike helmet for 30 days",
        "content_excerpt": "I make independent cycling reviews and tutorials.",
        "published_at": "2026-07-20T10:00:00+00:00",
        "captured_at": "2026-07-22T08:00:00+00:00",
        "author_name": "Alex Rides",
        "author_handle": "alexrides",
        "author_profile_url": "https://www.youtube.com/@alexrides",
        "content_hash": "mention-abc123",
        "confidence": "high",
    }
    mention.update(overrides)
    return mention


def test_converts_personal_creator_and_preserves_evidence_and_provenance():
    decision = convert_monitor_mention(creator_mention())

    assert decision.accepted is True
    row = decision.candidate
    assert row is not None
    assert row["creator_id"] == "youtube_alexrides"
    assert row["platform"] == "youtube"
    assert row["profile_url"] == "https://www.youtube.com/@alexrides"
    assert row["evidence_links"] == [
        "https://www.youtube.com/watch?v=abc123&utm_source=monitor"
    ]
    assert row["source_query"] == ["smart helmet review"]
    assert row["run_id"] == "monitor-run-42"
    assert row["needs_review"] is True
    assert row["review_status"] == "pending"
    assert row["kol_eligibility"] == "needs_review"
    assert row["market"] == ""
    assert "audience_age" in row["target_unknown_fields"]
    provenance = json.loads(row["source_provenance"])
    assert provenance["run_id"] == "monitor-run-42"
    assert provenance["source_urls"] == row["evidence_links"]


def test_explicit_creator_type_does_not_bypass_public_creator_evidence():
    decision = convert_monitor_mention(
        creator_mention(
            title="Morning commute",
            content_excerpt="",
            account_type="individual",
            author_handle="citycommuter",
            author_profile_url="",
            platform="instagram",
            source="web_monitor",
            source_url="https://example.com/posts/city-commute",
        )
    )

    assert decision.accepted is False
    assert decision.reason_code == "personal_creator_unconfirmed"


def test_explicit_creator_type_is_accepted_when_public_text_supports_creator_identity():
    decision = convert_monitor_mention(
        creator_mention(
            account_type="individual",
            author_handle="citycommuter",
            author_profile_url="",
            platform="instagram",
            source="web_monitor",
            source_url="https://example.com/posts/city-commute",
            title="My morning commute review",
            content_excerpt="I make cycling tutorials and review commuter equipment.",
        )
    )

    assert decision.accepted is True
    assert decision.candidate["profile_url"] == "https://www.instagram.com/citycommuter/"
    assert decision.candidate["market"] == ""
    assert decision.candidate["followers"] == ""


def test_rejects_non_creator_account_types_with_explicit_reasons():
    cases = {
        "brand": "excluded_brand",
        "organization": "excluded_organization",
        "media_publisher": "excluded_media_publisher",
        "retailer": "excluded_retailer",
    }

    for account_type, expected_reason in cases.items():
        decision = convert_monitor_mention(creator_mention(account_type=account_type))
        assert decision.accepted is False
        assert decision.reason_code == expected_reason
        assert decision.reason


def test_classifier_rejects_retailer_even_when_content_looks_like_a_review():
    decision = convert_monitor_mention(
        creator_mention(
            author_name="Downtown Bike Shop",
            author_handle="downtownbikeshop",
            title="Our smart helmet review",
            content_excerpt="Visit our store. We are an authorized dealer with bikes in stock.",
        )
    )

    assert decision.accepted is False
    assert decision.reason_code == "excluded_ibd_retailer"


def test_rejects_missing_or_non_public_evidence_and_missing_identity():
    missing_url = convert_monitor_mention(creator_mention(source_url=""))
    private_url = convert_monitor_mention(
        creator_mention(source_url="http://127.0.0.1/private-post")
    )
    missing_identity = convert_monitor_mention(
        creator_mention(
            author_name="",
            author_handle="",
            author_profile_url="",
            channel_id="",
        )
    )

    assert missing_url.reason_code == "missing_source_url"
    assert private_url.reason_code == "invalid_source_url"
    assert missing_identity.reason_code == "missing_author_identity"


def test_rejects_unknown_account_instead_of_guessing_personal_creator():
    decision = convert_monitor_mention(
        creator_mention(
            author_name="City Cycling",
            title="City cycling update",
            content_excerpt="News and updates.",
        )
    )

    assert decision.accepted is False
    assert decision.reason_code == "personal_creator_unconfirmed"


def test_batch_summary_is_deterministic_and_reports_each_rejection():
    mentions = [
        creator_mention(),
        creator_mention(run_id="run-brand", account_type="brand"),
        creator_mention(run_id="run-missing", source_url=""),
    ]

    first = convert_monitor_mentions(mentions)
    second = convert_monitor_mentions(mentions)

    assert first == second
    assert first["total_count"] == 3
    assert first["accepted_count"] == 1
    assert first["rejected_count"] == 2
    assert [row["reason_code"] for row in first["rejected"]] == [
        "excluded_brand",
        "missing_source_url",
    ]
    assert first["rejected"][0]["run_id"] == "run-brand"


def test_bridge_rows_round_trip_through_current_data_store(tmp_path):
    store = DataStore(data_root=tmp_path)
    summary = bridge_monitor_mentions(
        [creator_mention(source_file="data/processed/run-42_mentions_scored.jsonl")],
        store,
        source_file="data/processed/run-42_mentions_scored.jsonl",
    )

    assert summary["accepted_count"] == 1
    rows = store.load_discovery_candidates()
    assert len(rows) == 1
    assert rows[0]["creator_id"] == "youtube_alexrides"
    assert rows[0]["evidence_links"] == [
        "https://www.youtube.com/watch?v=abc123&utm_source=monitor"
    ]
    assert rows[0]["source_query"] == ["smart helmet review", "monitor_candidate_bridge"]
    assert rows[0]["review_status"] == "pending"
    assert rows[0]["needs_review"] is True
    assert json.loads(rows[0]["source_provenance"])["content_hash"] == "mention-abc123"


def test_profile_platform_mismatch_is_rejected():
    decision = convert_monitor_mention(
        creator_mention(
            platform="instagram",
            author_profile_url="https://www.youtube.com/@alexrides",
        )
    )

    assert decision.accepted is False
    assert decision.reason_code == "profile_platform_mismatch"


def test_profile_domain_identifies_platform_when_collector_is_generic():
    decision = convert_monitor_mention(
        creator_mention(
            platform="",
            source="web_monitor",
            account_type="creator",
            author_profile_url="https://www.instagram.com/alexrides/",
        )
    )

    assert decision.accepted is True
    assert decision.candidate["platform"] == "instagram"
    assert decision.candidate["mention_platform"] == ""

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from generate_weekly_report import generate_report, load_recent_data
from persistence import get_db_path, record_run, save_trend_snapshot, upsert_mentions
from score_mentions import (
    apply_brand_relevance,
    classify_sentiment,
    classify_severity,
    classify_topic,
    deduplicate,
    validate_mention,
)


def mention(**overrides):
    data = {
        "source": "web",
        "platform": "search",
        "query": "Lumos helmet",
        "source_url": "https://example.com/lumos",
        "title": "Lumos helmet update",
        "content_excerpt": "Lumos helmet discussion.",
        "published_at": "2026-01-14T12:00:00+00:00",
        "captured_at": "2026-01-14T13:00:00+00:00",
        "content_hash": "hash-1",
        "brand_scope": "lumos",
        "confidence": "medium",
        "score": 0,
        "num_comments": 0,
    }
    data.update(overrides)
    return data


def write_raw(root, records):
    raw_dir = root / "data" / "raw"
    raw_dir.mkdir(parents=True)
    with (raw_dir / "fixture_reddit.jsonl").open("w") as output:
        for record in records:
            output.write(json.dumps(record) + "\n")


def test_weekly_report_uses_published_window_and_warns_for_missing_dates(tmp_path):
    write_raw(tmp_path, [
        mention(content_hash="inside"),
        mention(
            source_url="https://example.com/old", content_hash="old",
            published_at="2026-01-07T12:00:00+00:00",
        ),
        mention(
            source_url="https://example.com/missing", content_hash="missing",
            published_at="",
        ),
    ])
    now = datetime(2026, 1, 15, 12, 0, 0)

    recent, quality = load_recent_data(tmp_path, now=now, include_quality=True)
    result = generate_report(tmp_path, now=now)
    report = Path(result["path"]).read_text()

    assert [record["content_hash"] for record in recent] == ["inside"]
    assert quality == {"missing_published_at": 1, "invalid_published_at": 0, "outside_window": 1}
    assert result["total"] == 1
    assert "总提及量**: 1" in report
    assert "时间字段质量警告" in report
    assert "缺失 1" in report


def test_deduplicate_normalizes_url_and_preserves_provenance():
    merged = deduplicate([
        mention(
            source="web", query="first query", content_hash="first-hash",
            source_url="HTTPS://Example.COM:443/path/?utm_source=newsletter#section",
            captured_at="2026-01-01T09:00:00+00:00",
        ),
        mention(
            source="reddit", platform="r/cycling", query="second query", content_hash="second-hash",
            source_url="https://example.com/path", captured_at="2026-01-02T09:00:00+00:00",
        ),
    ])

    assert len(merged) == 1
    record = merged[0]
    assert record["source_url"] == "https://example.com/path"
    assert record["sources"] == ["reddit", "web"]
    assert record["queries"] == ["first query", "second query"]
    assert record["first_seen_at"] == "2026-01-01T09:00:00+00:00"
    assert record["last_seen_at"] == "2026-01-02T09:00:00+00:00"


def test_sentiment_negation_and_unrelated_risk_downgrade():
    assert classify_sentiment(mention(content_excerpt="This Lumos helmet is not great.")) == "negative"
    assert classify_sentiment(mention(content_excerpt="This Lumos helmet has no problem at all.")) == "positive"

    unrelated = mention(
        title="Crash-tested helmet review", content_excerpt="A generic helmet crash review.",
        brand_scope="category", source_url="https://example.com/review", content_hash="unrelated",
    )
    assert not apply_brand_relevance(unrelated)
    assert unrelated["brand_scope"] == "category"
    assert classify_topic(unrelated) == "other"
    unrelated["sentiment"] = classify_sentiment(unrelated)
    unrelated["topic"] = classify_topic(unrelated)
    assert classify_severity(unrelated) == "low"
    assert validate_mention(unrelated) == "anomaly"
    assert "insufficient Lumos relevance" in unrelated["_validation_issues"]


def test_persistence_uses_explicit_base_dir_and_merges_url_provenance(tmp_path):
    primary_root = tmp_path / "primary"
    other_root = tmp_path / "other"
    first = mention(
        content_hash="stored-hash", source="web", query="first",
        source_url="https://example.com/item?utm_source=mail",
        captured_at="2026-01-01T09:00:00+00:00",
    )
    second = mention(
        content_hash="different-hash", source="reddit", query="second",
        source_url="https://example.com/item", captured_at="2026-01-02T09:00:00+00:00",
    )

    assert upsert_mentions([first], "run-1", primary_root) == (1, 0)
    assert upsert_mentions([second], "run-2", primary_root) == (0, 1)
    record_run("run-2", "weekly", {"total": 1}, primary_root)
    save_trend_snapshot([second], primary_root)

    assert get_db_path(primary_root).exists()
    assert not get_db_path(other_root).exists()
    with sqlite3.connect(get_db_path(primary_root)) as conn:
        row = conn.execute("SELECT source_url, sources_json, queries_json, first_seen_at, last_seen_at FROM mentions").fetchone()
        assert conn.execute("SELECT COUNT(*) FROM run_history").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM trend_snapshots").fetchone()[0] == 1

    assert row[0] == "https://example.com/item"
    assert json.loads(row[1]) == ["web", "reddit"]
    assert json.loads(row[2]) == ["first", "second"]
    assert row[3] == "2026-01-01T09:00:00+00:00"
    assert row[4] == "2026-01-02T09:00:00+00:00"


def test_deduplicate_is_order_independent_and_keeps_strongest_evidence():
    low = mention(
        source="web", platform="search", query="web query", content_hash="web-hash",
        source_url="https://example.com/shared", confidence="low", brand_scope="category",
        score=0, num_comments=0, action_owner="none", action_status="new",
    )
    high = mention(
        source="reddit", platform="r/cycling", query="reddit query", content_hash="reddit-hash",
        source_url="https://example.com/shared?utm_source=reddit", confidence="high", brand_scope="lumos",
        score=500, num_comments=80, action_owner="alice", action_status="in_review",
    )

    forward = deduplicate([low, high])
    reverse = deduplicate([high, low])

    assert forward == reverse
    assert forward[0]["source"] == "reddit"
    assert forward[0]["score"] == 500
    assert forward[0]["num_comments"] == 80
    assert forward[0]["confidence"] == "high"
    assert forward[0]["brand_scope"] == "lumos"
    assert forward[0]["action_owner"] == "alice"
    assert forward[0]["action_status"] == "in_review"


def test_malformed_url_normalization_does_not_abort_deduplication():
    malformed = mention(source_url="https://example.com:bad/path", content_hash="bad-port")
    assert deduplicate([malformed])[0]["source_url"] == "https://example.com:bad/path"


def test_repeated_collection_preserves_human_action_state(tmp_path):
    first = mention(
        content_hash="workflow", source_url="https://example.com/workflow",
        action_owner="alice", action_status="in_review",
    )
    repeated = mention(
        content_hash="workflow", source_url="https://example.com/workflow",
        captured_at="2026-01-15T14:00:00+00:00", action_owner="none", action_status="new",
    )

    upsert_mentions([first], "run-1", tmp_path)
    upsert_mentions([repeated], "run-2", tmp_path)

    with sqlite3.connect(get_db_path(tmp_path)) as conn:
        owner, status = conn.execute(
            "SELECT action_owner, action_status FROM mentions WHERE content_hash = 'workflow'"
        ).fetchone()
    assert (owner, status) == ("alice", "in_review")


def test_mixed_sentiment_is_visible_in_report_and_trend(tmp_path):
    write_raw(tmp_path, [mention(
        content_hash="mixed", title="Lumos is great but broken",
        content_excerpt="Lumos is great but broken.", score=100,
    )])
    now = datetime.fromisoformat("2026-01-15T12:00:00+00:00")

    report = generate_report(tmp_path, now=now, run_id="mixed-run")
    scored = load_recent_data(tmp_path, now=now)
    save_trend_snapshot(scored, tmp_path)

    assert report["mixed_pct"] == 100
    assert "混合 100%" in Path(report["path"]).read_text(encoding="utf-8")
    with sqlite3.connect(get_db_path(tmp_path)) as conn:
        assert conn.execute("SELECT mixed_pct FROM trend_snapshots").fetchone()[0] == 100

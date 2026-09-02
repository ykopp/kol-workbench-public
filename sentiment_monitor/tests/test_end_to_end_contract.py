"""Offline contract tests for the manually triggered social monitor."""

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock


SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import collect_web_mentions
import run_pipeline
from persistence import get_db_path


def _mention(content_hash, published_at, *, title="Lumos helmet review"):
    return {
        "source": "reddit",
        "platform": "r/cycling",
        "query": "Lumos helmet",
        "source_url": f"https://example.test/{content_hash}",
        "title": title,
        "content_excerpt": "Lumos helmet is useful for commuting.",
        "published_at": published_at,
        "captured_at": "2026-07-12T12:00:00+00:00",
        "content_hash": content_hash,
        "brand_scope": "lumos",
        "confidence": "medium",
        "score": 1,
        "num_comments": 2,
    }


def _write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")


def test_weekly_manual_run_is_windowed_auditable_and_offline(tmp_path):
    """Only collector output inside the requested window may reach report or SQLite."""
    base_dir = tmp_path / "manual-monitor"
    _write_jsonl(
        base_dir / "data" / "raw" / "historical.jsonl",
        [_mention("old", "2026-06-01T12:00:00+00:00", title="Old Lumos discussion")],
    )
    (base_dir / "data" / "competitors.json").write_text('{"competitors": {}}', encoding="utf-8")
    now = datetime(2026, 7, 12, 12, 0, tzinfo=timezone.utc)

    def collect_offline(base, step_name, module_name, **kwargs):
        assert base == base_dir
        assert kwargs["days"] == 7
        if module_name == "collect_reddit":
            _write_jsonl(
                base / "data" / "raw" / "manual-contract_reddit.jsonl",
                [_mention("fresh", "2026-07-10T12:00:00+00:00")],
            )
            return [{}], {
                "attempts": [{"method": "mock_reddit"}], "status": "success",
                "fresh_count": 1, "last_success_at": now.isoformat(), "error": None,
            }
        if module_name == "collect_youtube":
            return [], {
                "attempts": [{"method": "mock_youtube"}], "status": "empty",
                "fresh_count": 0, "last_success_at": None, "error": None,
            }
        assert module_name == "collect_web_mentions"
        assert kwargs["mode"] == "none"
        return [], {
            "attempts": [{"method": "none"}], "status": "skipped",
            "fresh_count": 0, "last_success_at": None, "error": "web source disabled",
        }

    with mock.patch.object(run_pipeline, "run_collection_step", side_effect=collect_offline) as collect_step, \
         mock.patch.object(run_pipeline, "SCRAPLING_AVAILABLE", False), \
         mock.patch.object(run_pipeline, "CRAWL4AI_AVAILABLE", False):
        report = run_pipeline.run_weekly(
            base_dir, days=7, web_source="none", run_id="manual-contract", now=now
        )

    assert collect_step.call_count == 3
    assert report["total"] == 1
    assert Path(report["path"]).exists()
    assert "Old Lumos discussion" not in Path(report["path"]).read_text(encoding="utf-8")

    summary_path = base_dir / "data" / "processed" / "latest_run_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["mode"] == "weekly"
    assert summary["window_end"] == now.isoformat()
    assert summary["window_start"] == "2026-07-05T12:00:00+00:00"
    assert {name: status["status"] for name, status in summary["sources"].items()} == {
        "reddit": "success", "youtube": "empty", "web": "skipped"
    }
    assert "cron" not in json.dumps(summary).lower()
    assert "scheduler" not in json.dumps(summary).lower()

    with sqlite3.connect(get_db_path(base_dir)) as connection:
        rows = connection.execute("SELECT content_hash FROM mentions").fetchall()
    assert rows == [("fresh",)]


def test_last30days_json_mapping_preserves_source_provenance_without_network(tmp_path):
    """The adapter JSON contract is mapped directly; no subprocess or network is needed."""
    base_dir = tmp_path / "manual-monitor"
    (base_dir / "data").mkdir(parents=True)
    evidence_path = tmp_path / "last30days.json"
    evidence_path.write_text(json.dumps({
        "topic": "Lumos smart bike helmet",
        "items_by_source": {
            "reddit": [{
                "item_id": "reddit-1", "url": "https://reddit.com/r/cycling/comments/1",
                "title": "Lumos rider feedback", "snippet": "Lumos is visible at night.",
                "published_at": "2026-07-10T12:00:00+00:00",
                "engagement": {"upvotes": 23, "comments": 4},
                "metadata": {"query": "Lumos helmet feedback"},
            }],
        },
    }), encoding="utf-8")

    runner = mock.Mock(return_value=evidence_path)
    with mock.patch.object(collect_web_mentions, "_get_last30days_runner", return_value=runner):
        results = collect_web_mentions.collect(base_dir, mode="last30days", days=14, run_id="l30d-contract")

    assert len(results) == 1
    result = results[0]
    assert result["platform"] == "reddit"
    assert result["query"] == "Lumos helmet feedback"
    assert result["score"] == 23
    assert result["num_comments"] == 4
    assert result["source_provenance"] == {
        "collector": "last30days", "source": "reddit", "item_id": "reddit-1",
        "output_path": str(evidence_path),
    }
    runner.assert_called_once()
    assert collect_web_mentions.get_last_collection_status()["status"] == "success"

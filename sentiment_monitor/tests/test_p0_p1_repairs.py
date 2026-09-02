import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import pytest


SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import competitor_monitor
import collect_competitor_website
import generate_daily_alert
import generate_weekly_report
import run_pipeline


def _source_statuses():
    return {
        name: {
            "attempts": [], "status": "success", "fresh_count": 1,
            "last_success_at": "2026-07-22T00:00:00+00:00", "error": None,
        }
        for name in ("reddit", "youtube", "web")
    }


def _scored(run_id="one-run"):
    return {
        "run_id": run_id, "total": 0, "raw_count": 0, "mentions": [],
        "by_source": {}, "by_sentiment": {}, "by_topic": {}, "by_severity": {},
    }


@pytest.mark.parametrize(
    ("failed_stage", "expected_status"),
    [("scoring", "failed"), ("persistence", "partial"), ("report", "failed")],
)
def test_core_stage_failures_reach_summary_and_require_nonzero_exit(tmp_path, failed_stage, expected_status):
    report_result = {"total": 0, "positive_pct": 0, "neutral_pct": 0, "negative_pct": 0}
    persist_result = (
        {"status": "failed", "error": "persistence failed"}
        if failed_stage == "persistence" else {"status": "success", "error": None}
    )
    score_patch = (
        mock.patch.object(run_pipeline, "score_and_save", side_effect=RuntimeError("scoring failed"))
        if failed_stage == "scoring"
        else mock.patch.object(run_pipeline, "score_and_save", return_value=_scored())
    )
    report_patch = (
        mock.patch.object(generate_weekly_report, "generate_report", side_effect=RuntimeError("report failed"))
        if failed_stage == "report"
        else mock.patch.object(generate_weekly_report, "generate_report", return_value=report_result)
    )

    with mock.patch.object(run_pipeline, "collect_sources", return_value=_source_statuses()), \
         score_patch, \
         mock.patch.object(run_pipeline, "run_persist", return_value=persist_result), \
         report_patch, \
         mock.patch.object(run_pipeline, "SCRAPLING_AVAILABLE", False), \
         mock.patch.object(run_pipeline, "CRAWL4AI_AVAILABLE", False):
        result = run_pipeline.run_weekly(tmp_path, run_id="one-run")

    summary = json.loads((tmp_path / "data/processed/latest_run_summary.json").read_text())
    assert result["exit_code"] == 1
    assert result["pipeline_status"] == expected_status
    assert summary["status"] == expected_status
    assert summary["exit_code"] == 1
    assert summary["stages"][failed_stage]["status"] == "failed"
    assert any(failed_stage in warning for warning in summary["quality_warnings"])


def test_weekly_run_uses_one_run_id_for_scoring_report_and_summary(tmp_path):
    now = datetime(2026, 7, 22, tzinfo=timezone.utc)
    with mock.patch.object(run_pipeline, "collect_sources", return_value=_source_statuses()), \
         mock.patch.object(run_pipeline, "run_persist", return_value={"status": "success", "error": None}), \
         mock.patch.object(run_pipeline, "SCRAPLING_AVAILABLE", False), \
         mock.patch.object(run_pipeline, "CRAWL4AI_AVAILABLE", False):
        result = run_pipeline.run_weekly(tmp_path, run_id="shared-run", now=now)

    summary = json.loads((tmp_path / "data/processed/latest_run_summary.json").read_text())
    assert summary["run_id"] == "shared-run"
    assert result["run_id"] == "shared-run"
    assert (tmp_path / "data/processed/shared-run_mentions_scored.jsonl").exists()
    assert Path(result["path"]).name == "shared-run_weekly_sentiment_report.md"
    assert "**Run ID**: shared-run" in Path(result["path"]).read_text(encoding="utf-8")


def test_partial_collector_state_is_preserved_in_pipeline_summary(tmp_path):
    sources = _source_statuses()
    sources["reddit"].update(status="partial", error="one endpoint timed out")
    stages = {
        name: {"status": "success", "error": None}
        for name in ("scoring", "persistence", "report")
    }

    summary = run_pipeline.write_run_summary(
        tmp_path, "partial-source", "weekly", 7, sources, stages=stages
    )

    assert summary["status"] == "partial"
    assert summary["exit_code"] == 2
    assert summary["sources"]["reddit"]["status"] == "partial"
    assert "timed out" in summary["quality_warnings"][0]


def test_cli_returns_pipeline_exit_code(tmp_path):
    with mock.patch.object(sys, "argv", ["run_pipeline.py", "weekly", "--base-dir", str(tmp_path)]), \
         mock.patch.object(run_pipeline, "run_weekly", return_value={"exit_code": 1}):
        assert run_pipeline.main() == 1


def test_competitor_cli_failure_writes_failed_summary_and_returns_nonzero(tmp_path):
    failed = {
        "pipeline_status": "failed", "exit_code": 1, "run_id": "competitor-run",
        "stage": {"status": "failed", "error": "report write failed"},
    }
    with mock.patch.object(sys, "argv", ["run_pipeline.py", "competitor", "--base-dir", str(tmp_path)]), \
         mock.patch.object(run_pipeline, "make_run_id", return_value="competitor-run"), \
         mock.patch.object(run_pipeline, "run_competitor", return_value=failed):
        assert run_pipeline.main() == 1

    summary = json.loads((tmp_path / "data/processed/latest_run_summary.json").read_text())
    assert summary["status"] == "failed"
    assert summary["stages"]["report"]["error"] == "report write failed"


def test_biweekly_summary_keeps_source_map_and_shared_run_id(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "competitors.json").write_text('{"competitors": {}}', encoding="utf-8")
    with mock.patch.object(run_pipeline, "collect_sources", return_value=_source_statuses()), \
         mock.patch.object(collect_competitor_website, "collect", return_value=[]), \
         mock.patch.object(run_pipeline, "score_and_save", return_value=_scored("biweekly-run")) as score, \
         mock.patch.object(run_pipeline, "run_persist", return_value={"status": "success", "error": None}), \
         mock.patch.object(run_pipeline, "CRAWL4AI_AVAILABLE", False):
        result = run_pipeline.run_biweekly(tmp_path, run_id="biweekly-run")

    summary = json.loads((tmp_path / "data/processed/latest_run_summary.json").read_text())
    assert summary["run_id"] == "biweekly-run"
    assert set(summary["sources"]) == {"reddit", "youtube", "web"}
    assert result["exit_code"] == 0
    score.assert_called_once_with(
        tmp_path, days=14, now=mock.ANY, run_id="biweekly-run"
    )


def test_daily_alert_enforces_window_and_deduplicates_processed_runs(tmp_path):
    processed = tmp_path / "data/processed"
    processed.mkdir(parents=True)
    current = {
        "source": "web", "platform": "web", "source_url": "https://example.test/current",
        "title": "Current Lumos crash", "content_excerpt": "Lumos crash sent rider to hospital",
        "published_at": "2026-07-21T18:00:00+00:00", "captured_at": "2026-07-21T19:00:00+00:00",
        "content_hash": "current", "brand_scope": "lumos", "confidence": "high",
        "topic": "safety", "sentiment": "negative", "severity": "critical", "score": 100,
    }
    old = {**current, "source_url": "https://example.test/old", "content_hash": "old", "published_at": "2020-01-01T00:00:00+00:00"}
    for name, records in (("run-a", [current, old]), ("run-b", [current])):
        (processed / f"{name}_mentions_scored.jsonl").write_text(
            "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
        )

    result = generate_daily_alert.generate_alerts(
        tmp_path, days=1, now=datetime(2026, 7, 22, tzinfo=timezone.utc), run_id="daily-window"
    )

    report = Path(result["report_path"]).read_text(encoding="utf-8")
    assert result["total_mentions"] == 1
    assert result["alert_count"] == 1
    assert "Current Lumos crash" in report
    assert "https://example.test/old" not in report


def test_daily_alert_scores_raw_collector_defaults_inside_window(tmp_path):
    raw = tmp_path / "data/raw"
    raw.mkdir(parents=True)
    mention = {
        "source": "web", "platform": "web", "source_url": "https://example.test/raw",
        "title": "Lumos crash", "content_excerpt": "Lumos crash sent rider to hospital",
        "published_at": "2026-07-21T18:00:00+00:00", "captured_at": "2026-07-21T19:00:00+00:00",
        "content_hash": "raw-current", "brand_scope": "lumos", "confidence": "high",
        "topic": "other", "sentiment": "neutral", "severity": "low", "score": 10,
    }
    (raw / "run_web.jsonl").write_text(json.dumps(mention) + "\n", encoding="utf-8")

    result = generate_daily_alert.generate_alerts(
        tmp_path, days=1, now=datetime(2026, 7, 22, tzinfo=timezone.utc), run_id="raw-daily"
    )

    assert result["critical"] == 1


def test_competitor_snapshot_returns_change_fields_and_meta_method(tmp_path):
    pages = {"Brand": "https://brand.test"}
    snapshots = [
        {"brand": "Brand", "url": "https://brand.test", "status": 200, "html_hash": "old", "title": "Old"},
        {"brand": "Brand", "url": "https://brand.test", "status": 200, "html_hash": "new", "title": "New"},
    ]
    with mock.patch.object(competitor_monitor, "COMPETITOR_PAGES", pages), \
         mock.patch.object(competitor_monitor, "make_run_id", side_effect=["run-1", "run-2"]), \
         mock.patch.object(competitor_monitor, "snapshot_page", side_effect=snapshots):
        competitor_monitor.run_page_snapshot(tmp_path)
        changed = competitor_monitor.run_page_snapshot(tmp_path)

    assert changed[0]["change_detected"] is True
    assert changed[0]["previous_hash"] == "old"

    response = mock.Mock(status_code=200)
    response.json.return_value = {"data": [{"id": "ad-1"}]}
    with mock.patch.object(competitor_monitor.requests, "get", return_value=response):
        ads = competitor_monitor.search_facebook_ads("Brand", access_token="token")
    assert ads["method"] == "api"
    assert ads["_method"] == "api"
def test_scrapling_social_is_opt_in_and_does_not_spawn_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(
        run_pipeline.subprocess,
        "Popen",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("must not spawn")),
    )

    rows, stage = run_pipeline.run_scrapling_social(tmp_path, enabled=False)

    assert rows == []
    assert stage["status"] == "skipped"

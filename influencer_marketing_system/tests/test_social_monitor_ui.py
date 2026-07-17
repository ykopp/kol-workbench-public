import json
import subprocess

import influencer_marketing_system.app as app


def test_social_monitor_summary_normalizes_current_and_legacy_source_shapes(tmp_path):
    current_path = tmp_path / "latest_run_summary.json"
    current_path.write_text(
        json.dumps(
            {
                "run_id": "run-current",
                "mode": "weekly",
                "window_start": "2026-07-01",
                "window_end": "2026-07-07",
                "generated_at": "2026-07-08T09:00:00Z",
                "sources": {
                    "youtube": {"attempted": True, "status": "success", "fresh_count": 4, "last_success_at": "2026-07-08T08:00:00Z"},
                    "reddit": {"attempted": True, "status": "failed", "error": "OAuth unavailable"},
                    "web_search": {"attempted": True, "status": "ok", "new_count": 3},
                    "instagram": {"attempted": False, "status": "skipped"},
                },
                "quality_warnings": ["Web coverage is partial"],
            }
        ),
        encoding="utf-8",
    )

    summary = app.load_social_monitor_summary(current_path)
    cards = {card["key"]: card for card in app.social_monitor_source_cards(summary)}

    assert summary["run_id"] == "run-current"
    assert summary["quality_warnings"] == ["Web coverage is partial"]
    assert app.social_monitor_fresh_count(summary) == 7
    assert cards["youtube"]["state"] == "Ready"
    assert cards["reddit"]["state"] == "Failed"
    assert cards["web"]["state"] == "Ready"
    assert cards["instagram"]["state"] == "Review"

    legacy_sources = app.normalize_social_monitor_sources(
        [{"platform": "TikTok", "state": "completed", "fresh_mentions": 2, "succeeded_at": "now"}]
    )
    assert legacy_sources[0]["key"] == "tiktok"
    assert legacy_sources[0]["fresh_count"] == 2
    assert app.social_monitor_source_state(legacy_sources[0]) == "Ready"
    assert app.social_monitor_source_state(None) == "Not reported"


def test_social_monitor_loaders_select_latest_report_and_current_run_mentions(tmp_path):
    reports_root = tmp_path / "reports"
    weekly_dir = reports_root / "weekly"
    weekly_dir.mkdir(parents=True)
    (weekly_dir / "older.md").write_text("# Older", encoding="utf-8")
    latest = weekly_dir / "latest.md"
    latest.write_text("# Current\nrun-77\n2026-07-01 to 2026-07-07", encoding="utf-8")

    report = app.load_latest_social_monitor_report("weekly", reports_root)
    assert report["path"].endswith("latest.md")
    assert app.social_monitor_report_scope(
        report,
        {"run_id": "run-77", "window_start": "2026-07-01", "window_end": "2026-07-07"},
    )[0] is True

    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    mention_path = processed_dir / "run-77_mentions_scored.jsonl"
    mention_path.write_text(
        "\n".join(
            [
                json.dumps({"title": "Safety review", "source_type": "youtube", "severity": "high", "source_url": "https://example.com/a", "collected_at": "2026-07-03"}),
                json.dumps({"title": "Competitor post", "source_type": "reddit", "competitors": ["Sena"], "source_url": "https://example.com/b", "collected_at": "2026-07-03"}),
            ]
        ),
        encoding="utf-8",
    )

    mentions = app.load_latest_social_monitor_mentions(
        {"run_id": "run-77", "window_start": "2026-07-01", "window_end": "2026-07-07"},
        processed_dir,
    )
    sections = app.social_monitor_evidence_sections(mentions["mentions"])

    assert mentions["is_current_window"] is True
    assert len(mentions["mentions"]) == 2
    assert sections["Risks"][0]["Evidence URL"] == "https://example.com/a"
    assert sections["Competitors"][0]["Evidence URL"] == "https://example.com/b"


def test_social_monitor_manual_cli_uses_pipeline_script_and_requested_mode(tmp_path, monkeypatch):
    pipeline = tmp_path / "run_pipeline.py"
    pipeline.write_text("# test pipeline", encoding="utf-8")
    captured = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(command, 0, stdout="done", stderr="")

    monkeypatch.setattr(app.subprocess, "run", fake_run)

    result = app.run_social_monitor_pipeline("Biweekly", script_path=pipeline, cwd=tmp_path, timeout=321)

    assert result.ok is True
    assert captured["command"] == [app.sys.executable, str(pipeline), "biweekly"]
    assert captured["kwargs"]["cwd"] == str(tmp_path)
    assert captured["kwargs"]["timeout"] == 321
    assert app.run_social_monitor_pipeline("cron", script_path=pipeline).ok is False


def test_social_monitor_empty_state_is_explicit_without_upstream_artifacts(tmp_path):
    summary = app.load_social_monitor_summary(tmp_path / "latest_run_summary.json")
    reports = [app.load_latest_social_monitor_report("weekly", tmp_path / "reports")]
    mentions = app.load_latest_social_monitor_mentions(summary, tmp_path / "processed")
    messages = app.social_monitor_empty_state(summary, reports, mentions)

    assert any("No run summary yet" in message for message in messages)
    assert any("No weekly or biweekly report" in message for message in messages)
    assert any("No processed mention JSONL" in message for message in messages)

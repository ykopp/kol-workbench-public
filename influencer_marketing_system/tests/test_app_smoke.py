import subprocess
from pathlib import Path

import influencer_marketing_system.app as app
from influencer_marketing_system.scripts import team_quickstart
from influencer_marketing_system.shared.models import ContentMetric
from streamlit.testing.v1 import AppTest


def test_app_imports_and_exposes_core_loaders():
    assert app.INSTAGRAM_DISCOVERY_QUERY_DIAGNOSTICS_CSV_PATH.name == "instagram_discovery_query_diagnostics.csv"
    assert callable(app.load_profiles)
    assert callable(app.load_data_quality)
    assert callable(app.load_instagram_discovery_quality)
    assert callable(app.load_tiktok_discovery_quality)
    assert callable(app.load_discovery_candidates)
    assert callable(app.load_raw_instagram_discovery_candidates)
    assert callable(app.instagram_query_diagnostics_rows)
    assert callable(app.instagram_search_results_template_csv)
    assert callable(app.tiktok_search_results_template_csv)
    assert callable(app.creator_context_lookup)
    assert callable(app.add_context_and_link_columns)
    assert callable(app.load_instagram_session_health)
    assert callable(app.load_text_file)
    assert callable(app.load_saved_l2_data)
    assert callable(app.load_saved_l3_data)
    assert callable(app.load_candidate_pool)
    assert callable(app.format_status_history_rows)
    assert callable(app.with_objective_score_columns)
    assert callable(app.run_skill_powered_discovery)
    assert callable(app.execute_team_quick_search)
    assert callable(app.l3_recommendation_readiness)
    assert callable(app.l3_recommendation_readiness_detail)
    assert callable(app.with_l3_readiness_columns)
    assert callable(app.l3_readiness_counts)
    assert callable(app.trust_coverage_cards)
    assert callable(app.l3_data_quality_summary)
    assert callable(app.l3_data_quality_caption)
    assert callable(app.l3_data_quality_warnings)
    assert callable(app.load_pipeline_health)
    assert callable(app.pipeline_health_messages)
    assert callable(app.pipeline_step_status)
    assert callable(app.pipeline_run_succeeded)
    assert callable(app.run_pipeline)
    assert callable(app.load_last30days_evidence_summary)
    assert callable(app.load_last30days_diagnostics)
    assert callable(app.last30days_status_cards)
    assert callable(app.render_last30days_status_panel)


def test_execute_team_quick_search_forwards_budget_and_progress(tmp_path, monkeypatch):
    captured = {}
    progress_callback = lambda event: None

    class Result:
        def to_dict(self):
            return {"rows": [], "run_id": "test-run"}

    def fake_run_team_quick_search(**kwargs):
        captured.update(kwargs)
        return Result()

    monkeypatch.setattr(team_quickstart, "run_team_quick_search", fake_run_team_quick_search)
    monkeypatch.setattr(app, "_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(app, "_REPORTS_DIR", tmp_path / "reports")

    result = app.execute_team_quick_search(
        platform="instagram",
        market="Global",
        topic="urban cycling",
        max_queries=4,
        use_opencli_instagram=True,
        use_ego_browser_fallback=True,
        search_time_budget_sec=33,
        progress_callback=progress_callback,
    )

    assert result["run_id"] == "test-run"
    assert captured["search_time_budget_sec"] == 33
    assert captured["use_opencli_instagram"] is True
    assert captured["use_ego_browser_fallback"] is True
    assert captured["progress_callback"] is progress_callback


def test_search_run_ui_state_distinguishes_no_candidates_from_failure():
    state = app.search_run_ui_state({"status": "success", "candidate_count": 0})

    assert state["label"] == "Search complete: no candidates"
    assert state["expanded"] is True


def test_run_pipeline_passes_filters_and_instagram_budget_to_l1_cli(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="ok", stderr="")

    monkeypatch.setattr(app.subprocess, "run", fake_run)

    output = app.run_pipeline(
        "brand",
        "youtube,instagram",
        (10_000, 50_000),
        instagram_live_max_queries=3,
        instagram_live_max_results=12,
        instagram_enrich=True,
        instagram_session_enrich=True,
        instagram_session_max_profiles=7,
        instagram_search_results_file="/tmp/ig_search.csv",
        tiktok_live_max_queries=4,
        tiktok_live_max_results=15,
        tiktok_search_results_file="/tmp/tiktok_search.csv",
        tiktok_firecrawl=True,
    )

    assert output == "ok"
    assert "--follower-min" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--follower-min") + 1] == "10000"
    assert "--follower-max" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--follower-max") + 1] == "50000"
    assert "--instagram-live-max-queries" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--instagram-live-max-queries") + 1] == "3"
    assert "--instagram-live-max-results" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--instagram-live-max-results") + 1] == "12"
    assert "--instagram-enrich" in captured["cmd"]
    assert "--instagram-session-enrich" in captured["cmd"]
    assert "--instagram-session-max-profiles" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--instagram-session-max-profiles") + 1] == "7"
    assert "--instagram-search-results-file" in captured["cmd"]
    assert captured["cmd"][captured["cmd"].index("--instagram-search-results-file") + 1] == "/tmp/ig_search.csv"
    assert captured["cmd"][captured["cmd"].index("--tiktok-live-max-queries") + 1] == "4"
    assert captured["cmd"][captured["cmd"].index("--tiktok-live-max-results") + 1] == "15"
    assert captured["cmd"][captured["cmd"].index("--tiktok-search-results-file") + 1] == "/tmp/tiktok_search.csv"
    assert "--tiktok-firecrawl" in captured["cmd"]
    assert captured["kwargs"]["timeout"] == 120
    assert output.ok is True


def test_run_pipeline_marks_subprocess_failures(monkeypatch):
    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 7, stdout="partial output\n", stderr="fatal error\n")

    monkeypatch.setattr(app.subprocess, "run", fake_run)

    output = app.run_pipeline("brand")

    assert output.ok is False
    assert output.returncode == 7
    assert "Pipeline failed with exit code 7" in output
    assert "partial output" in output
    assert "fatal error" in output
    assert app.pipeline_run_succeeded(output) is False


def test_social_monitor_partial_summary_is_not_presented_as_full_success(monkeypatch, tmp_path):
    summary = tmp_path / "data" / "processed" / "latest_run_summary.json"
    summary.parent.mkdir(parents=True)
    summary.write_text('{"status":"partial","sources":{}}', encoding="utf-8")

    monkeypatch.setattr(
        app.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, stdout="done", stderr=""),
    )
    script = tmp_path / "run_pipeline.py"
    script.write_text("", encoding="utf-8")

    result = app.run_social_monitor_pipeline("weekly", script_path=script, cwd=tmp_path)

    assert result.status == "partial"
    assert result.ok is True
    assert "completed partially" in result


def test_creator_engagement_rate_map_averages_only_known_values():
    rates = app.creator_engagement_rate_map(
        [
            ContentMetric(creator_id="creator_a", engagement_rate=4.0),
            ContentMetric(creator_id="creator_a", engagement_rate=8.0),
            ContentMetric(creator_id="creator_b", engagement_rate=None),
        ]
    )

    assert rates == {"creator_a": 6.0}


def test_pipeline_health_helpers_filter_messages_and_status():
    summary = {
        "issues": [
            "analysis_results.json creator_results count (1) does not match creator_profiles.tsv count (2); rerun L2",
            "outreach_results.json was generated from 1 profiles but creator_profiles.tsv has 2; rerun L3",
        ],
        "warnings": [
            "content_metrics.jsonl has platform/creator_id mismatches",
        ],
    }

    issues, warnings = app.pipeline_health_messages(summary, ("analysis_results",))
    assert issues == [summary["issues"][0]]
    assert warnings == []
    assert app.pipeline_step_status(True, summary, ("analysis_results",)) == "Repair"
    assert app.pipeline_step_status(True, summary, ("content_metrics",)) == "Review"
    assert app.pipeline_step_status(False, summary, ("analysis_results",)) == "Missing"


def test_run_skill_powered_discovery_builds_cli_command(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout="done", stderr="")

    monkeypatch.setattr(app.subprocess, "run", fake_run)

    output = app.run_skill_powered_discovery(
        platform="Instagram",
        market="North America",
        max_results=25,
        live_web=True,
        firecrawl=True,
        enrich=True,
        search_results_file="/tmp/search.tsv",
        queries=["bike helmet reviewer", "urban cycling creator"],
    )

    assert output == "done"
    assert captured["cmd"][:3] == [
        app.sys.executable,
        "-m",
        "influencer_marketing_system.scripts.discover_kol_candidates",
    ]
    assert captured["cmd"][captured["cmd"].index("--platform") + 1] == "instagram"
    assert captured["cmd"][captured["cmd"].index("--market") + 1] == "North America"
    assert captured["cmd"][captured["cmd"].index("--max-results") + 1] == "25"
    assert "--live-web" in captured["cmd"]
    assert "--firecrawl" in captured["cmd"]
    assert "--enrich" in captured["cmd"]
    assert "--search-results-file" in captured["cmd"]
    assert captured["cmd"].count("--query") == 2
    assert captured["kwargs"]["timeout"] == 180


def test_load_instagram_session_health_reports_unavailable_on_error(monkeypatch):
    original_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "influencer_marketing_system.layer1_collection.sources.instagram_source":
            raise RuntimeError("boom")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)
    health = app.load_instagram_session_health()

    assert health["status"] == "unavailable"
    assert "boom" in health["message"]


def test_load_instagram_discovery_quality_handles_json(monkeypatch, tmp_path):
    path = tmp_path / "ig_quality.json"
    path.write_text('{"candidate_count": 3, "missing_followers_ratio": 0.5}', encoding="utf-8")
    monkeypatch.setattr(app, "INSTAGRAM_DISCOVERY_QUALITY_PATH", path)

    assert app.load_instagram_discovery_quality()["candidate_count"] == 3

    path.write_text("{broken", encoding="utf-8")
    assert "load_error" in app.load_instagram_discovery_quality()


def test_load_raw_instagram_discovery_candidates_keeps_candidate_artifact_separate(tmp_path):
    path = tmp_path / "instagram_discovery_candidates.json"
    path.write_text(
        '[{"creator_id": "ig_a", "name": "Candidate A", "profile_url": "https://instagram.com/a"}]',
        encoding="utf-8",
    )

    rows, error = app.load_raw_instagram_discovery_candidates(path)

    assert error == ""
    assert rows[0]["creator_id"] == "ig_a"

    path.write_text('{"not": "a list"}', encoding="utf-8")
    rows, error = app.load_raw_instagram_discovery_candidates(path)
    assert rows == []
    assert "did not contain a candidate list" in error


def test_load_last30days_evidence_summary_handles_saved_counts(tmp_path):
    path = tmp_path / "last30days_evidence_summary.json"
    path.write_text(
        """
        {
          "topics": ["urban cycling", "helmet reviews"],
          "evidence_items": [{"source": "reddit"}, {"source": "youtube"}],
          "last_imported_at": "2026-07-09T10:00:00"
        }
        """,
        encoding="utf-8",
    )

    summary = app.load_last30days_evidence_summary(path)

    assert summary["exists"] is True
    assert summary["topic_count"] == 2
    assert summary["item_count"] == 2
    assert summary["last_imported_at"] == "2026-07-09T10:00:00"

    path.write_text("{broken", encoding="utf-8")
    assert "load_error" in app.load_last30days_evidence_summary(path)


def test_last30days_status_cards_show_optional_runtime_and_public_social_search():
    cards = app.last30days_status_cards(
        {
            "runtime_ready": False,
            "available_sources": ["reddit", "youtube", "grounding"],
            "unavailable_sources": {
                "instagram": "Handled by Find KOLs via OpenCLI/public web",
                "tiktok": "Handled by Find KOLs via public web",
            },
            "summary": {
                "exists": True,
                "topic_count": 3,
                "item_count": 14,
                "last_imported_at": "2026-07-09T10:00:00",
            },
        }
    )

    assert cards[0] == ("Recent Signals", "Optional", "Recent public evidence layer; app continues without it.")
    assert cards[1][1] == "Reddit, YouTube, Web grounding"
    assert cards[2][1] == "Public web"
    assert "Free candidate discovery" in cards[2][2]
    assert cards[3][1] == "3 topics / 14 items"


def test_instagram_query_diagnostics_rows_formats_quality_summary():
    rows = app.instagram_query_diagnostics_rows(
        {
            "diagnostics": {
                "query_diagnostics": [
                    {
                        "index": 1,
                        "query": 'site:instagram.com "bike commuter"',
                        "search_result_count": 8,
                        "candidate_key_count": 2,
                        "status": "ok",
                    },
                    {
                        "index": 2,
                        "query": 'site:instagram.com "helmet"',
                        "status": "error",
                        "error": "blocked",
                    },
                ]
            }
        }
    )

    assert rows == [
        {
            "index": 1,
            "query": 'site:instagram.com "bike commuter"',
            "search_result_count": 8,
            "candidate_key_count": 2,
            "status": "ok",
            "error": "",
        },
        {
            "index": 2,
            "query": 'site:instagram.com "helmet"',
            "search_result_count": 0,
            "candidate_key_count": 0,
            "status": "error",
            "error": "blocked",
        },
    ]


def test_instagram_search_results_template_matches_import_schema(tmp_path):
    from influencer_marketing_system.scripts.discover_kol_candidates import load_search_result_rows

    path = tmp_path / "instagram_search_results_template.csv"
    path.write_text(app.instagram_search_results_template_csv(), encoding="utf-8")

    rows, delimiter, columns = load_search_result_rows(path)

    assert delimiter == ","
    assert {"title", "snippet", "url", "query"}.issubset(columns)
    assert rows[0]["url"] == "https://www.instagram.com/example_creator/"


def test_load_text_file_returns_content_missing_and_errors(monkeypatch, tmp_path):
    path = tmp_path / "artifact.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")

    content, error = app.load_text_file(path)
    assert content == "a,b\n1,2\n"
    assert error == ""

    content, error = app.load_text_file(tmp_path / "missing.csv")
    assert content == ""
    assert error == ""

    def broken_read_text(*args, **kwargs):
        raise OSError("permission denied")

    monkeypatch.setattr(Path, "read_text", broken_read_text)
    content, error = app.load_text_file(path)
    assert content == ""
    assert "permission denied" in error


def test_load_saved_l2_data_returns_error_for_bad_json(tmp_path):
    path = tmp_path / "analysis_results.json"
    path.write_text("{broken", encoding="utf-8")

    data, error = app.load_saved_l2_data(path)

    assert data is None
    assert "Failed to read analysis_results.json" in error


def test_load_saved_l3_data_handles_current_legacy_and_bad_json(tmp_path):
    path = tmp_path / "outreach_results.json"
    path.write_text(
        """
        {
          "recommendations": [
            {"name": "Creator A", "priority": "P0"},
            {"name": "Creator B", "priority": "reserve"}
          ],
          "db_stats": {"total": 2},
          "data_quality": {"analysis_rows_loaded": 1, "warnings": ["ok"]}
        }
        """,
        encoding="utf-8",
    )

    data, error = app.load_saved_l3_data(path)
    assert error == ""
    assert data["db_stats"]["total"] == 2
    assert data["data_quality"]["warnings"] == ["ok"]
    assert [row["name"] for row in data["shortlist"]] == ["Creator A"]

    path.write_text('{"top_recommendations": [{"name": "Legacy", "priority": "P1"}]}', encoding="utf-8")
    data, error = app.load_saved_l3_data(path)
    assert error == ""
    assert data["results"][0]["name"] == "Legacy"
    assert "legacy top_recommendations format" in data["data_quality"]["warnings"][0]
    assert "missing data_quality coverage" in data["data_quality"]["warnings"][1]

    path.write_text('{"recommendations": [{"name": "Mid Legacy", "priority": "P0"}]}', encoding="utf-8")
    data, error = app.load_saved_l3_data(path)
    assert error == ""
    assert data["results"][0]["name"] == "Mid Legacy"
    assert "missing data_quality coverage" in data["data_quality"]["warnings"][0]

    path.write_text("{broken", encoding="utf-8")
    data, error = app.load_saved_l3_data(path)
    assert data is None
    assert "Failed to read outreach_results.json" in error


def test_load_candidate_pool_returns_displayable_error(monkeypatch, tmp_path):
    import influencer_marketing_system.layer3_outreach.pool_manager.candidate_db as candidate_db

    class BrokenCandidateDB:
        def __init__(self, db_path=None):
            raise RuntimeError("db locked")

    monkeypatch.setattr(candidate_db, "CandidateDB", BrokenCandidateDB)

    candidates, stats, error = app.load_candidate_pool(db_path=tmp_path / "candidates.db")

    assert candidates == []
    assert stats == {}
    assert "db locked" in error


def test_format_status_history_rows_normalizes_candidate_db_rows():
    rows = app.format_status_history_rows(
        [
            {
                "creator_id": "creator_1",
                "old_status": "candidate",
                "new_status": "contacted",
                "notes": "sent first DM",
                "changed_at": "2026-06-12T10:00:00",
            },
            {
                "creator_id": "creator_1",
                "old_status": "contacted",
                "new_status": "negotiating",
            },
        ]
    )

    assert rows == [
        {
            "changed_at": "2026-06-12T10:00:00",
            "from": "candidate",
            "to": "contacted",
            "notes": "sent first DM",
        },
        {
            "changed_at": "",
            "from": "contacted",
            "to": "negotiating",
            "notes": "",
        },
    ]


def test_with_objective_score_columns_expands_dict_and_json():
    rows = app.with_objective_score_columns(
        [
            {
                "name": "A",
                "objective_scores": {
                    "awareness": 80.5,
                    "review_authority": 70,
                    "conversion": 60,
                    "competitor_audience": 50,
                },
            },
            {
                "name": "B",
                "objective_scores": '{"awareness": 40, "conversion": 20}',
            },
            {
                "name": "C",
                "objective_scores": "{broken",
            },
        ]
    )

    assert rows[0]["awareness_score"] == 80.5
    assert rows[0]["review_authority_score"] == 70
    assert rows[1]["awareness_score"] == 40
    assert rows[1]["conversion_score"] == 20
    assert rows[2]["awareness_score"] == ""


def test_creator_context_and_link_columns_mark_history_and_candidates():
    profiles = app.pd.DataFrame(
        [
            {
                "creator_id": "hist_1",
                "name": "History",
                "source": "brand_internal",
                "profile_url": "https://example.com/history",
            }
        ]
    )
    discovery = [
        {
            "creator_id": "cand_1",
            "name": "Candidate",
            "source": "live_web",
            "profile_url": "https://example.com/candidate",
        }
    ]

    context = app.creator_context_lookup(profiles, discovery)
    rows = app.add_context_and_link_columns(
        [
            {"creator_id": "hist_1", "name": "History", "evidence_links": ["https://youtu.be/a"]},
            {"creator_id": "cand_1", "name": "Candidate", "evidence_links": '["https://youtu.be/b"]'},
        ],
        context,
    )

    assert context["hist_1"]["library_context"] == "history"
    assert context["cand_1"]["library_context"] == "candidate"
    assert rows[0]["profile_url"] == "https://example.com/history"
    assert rows[0]["evidence_url"] == "https://youtu.be/a"
    assert rows[1]["source_context"] == "live_web"
    assert rows[1]["evidence_url"] == "https://youtu.be/b"


def test_l3_recommendation_readiness_distinguishes_evidence_states():
    rows = app.with_l3_readiness_columns(
        [
            {
                "priority": "P1",
                "evidence_links": ["https://youtu.be/evidence"],
                "scoring_confidence": 0.82,
                "suggested_collab_type": "review",
                "data_quality_notes": "",
            },
            {
                "priority": "reserve",
                "evidence_links": [],
                "scoring_confidence": 0.35,
                "suggested_collab_type": "manual_review",
                "data_quality_notes": "missing_content_evidence, needs_manual_review",
            },
            {
                "priority": "P2",
                "evidence_links": '["https://youtu.be/manual"]',
                "scoring_confidence": 0.42,
                "suggested_collab_type": "manual_review",
                "data_quality_notes": "needs_manual_review",
            },
        ]
    )

    assert [row["recommendation_readiness"] for row in rows] == [
        "Evidence-backed",
        "Needs evidence",
        "Manual review",
    ]
    assert "Data is insufficient" in rows[1]["readiness_note"]
    assert app.l3_readiness_counts(rows)["Needs evidence"] == 1


def test_trust_coverage_cards_prefers_health_and_falls_back_to_existing_quality():
    l3_data = {
        "results": [
            {
                "evidence_links": ["https://youtu.be/evidence"],
                "scoring_confidence": 0.8,
                "suggested_collab_type": "review",
                "priority": "P1",
            },
            {
                "evidence_links": [],
                "scoring_confidence": 0.3,
                "suggested_collab_type": "manual_review",
                "priority": "reserve",
                "data_quality_notes": "missing_content_evidence",
            },
        ],
        "data_quality": {"analysis_coverage_ratio": 0.5, "profiles_without_l2_analysis": 2},
    }

    cards = app.trust_coverage_cards(
        {"creator_profile_count": 10, "evidence_coverage_ratio": 0.7},
        {"content_metric_count": 12, "covered_creator_count": 4, "low_confidence_count": 3},
        l3_data,
    )

    assert cards[0] == ("Evidence Coverage", "70%", "Health-check evidence coverage")
    assert cards[1][1] == "12"
    assert cards[2][1] == "1"
    assert cards[3][1] == "1"

    fallback_cards = app.trust_coverage_cards(
        {"creator_profile_count": 10, "l3_data_quality": {"analysis_coverage_ratio": 0.4, "profiles_without_l2_analysis": 6}},
        {"content_metric_count": 3},
        {},
    )
    assert fallback_cards[0] == ("Evidence Coverage", "40%", "L3 analysis coverage fallback")
    assert fallback_cards[3][1] == "6"


def test_sort_recommendations_for_objective_uses_goal_specific_scores():
    rows = [
        {
            "name": "Balanced",
            "cooperation_score": 80,
            "objective_scores": {
                "awareness": 40,
                "review_authority": 50,
                "conversion": 95,
                "competitor_audience": 30,
            },
        },
        {
            "name": "Awareness",
            "cooperation_score": 70,
            "objective_scores": {
                "awareness": 99,
                "review_authority": 40,
                "conversion": 20,
                "competitor_audience": 80,
            },
        },
        {
            "name": "Missing",
            "cooperation_score": 90,
            "objective_scores": "{broken",
        },
    ]

    assert app.sort_recommendations_for_objective(rows, "综合评分")[0]["name"] == "Missing"
    assert app.sort_recommendations_for_objective(rows, "曝光破圈")[0]["name"] == "Awareness"
    assert app.sort_recommendations_for_objective(rows, "转化带货")[0]["name"] == "Balanced"
    assert app.sort_recommendations_for_objective(rows, "评测背书")[-1]["name"] == "Missing"


def test_target_view_rows_and_report_include_goal_oriented_section():
    creator_results = [
        {
            "name": "Review Creator",
            "platform": "youtube",
            "composite_score": 72,
            "content_quality_score": 91,
            "content_spread_score": 55,
            "audience_match_score": 63,
        },
        {
            "name": "Awareness Creator",
            "platform": "instagram",
            "composite_score": 70,
            "objective_scores": {
                "awareness": 95,
                "review_authority": 40,
                "conversion": 30,
                "competitor_audience": 50,
            },
        },
    ]

    target_rows = app.target_view_rows(creator_results)
    report = app._generate_report(
        {
            "creator_results": creator_results,
            "data_quality": {
                "content_metric_count": 12,
                "covered_creator_count": 3,
                "missing_published_at_pct": 25.0,
                "missing_views_pct": 16.67,
                "missing_likes_count": 2,
                "low_confidence_count": 1,
                "quality_flags": ["missing_views", "low_confidence"],
            },
        },
        app.pd.DataFrame(),
    )

    assert target_rows[0]["name"] == "Awareness Creator"
    assert target_rows[0]["best_target"] == "曝光破圈"
    assert "## 5. 目标导向推荐视角" in report
    assert "## 6. 数据质量与证据覆盖" in report
    assert "内容证据样本：12 条" in report
    assert "质量标记：missing_views, low_confidence" in report
    assert "按曝光、评测、转化、竞品受众四类目标分拆 shortlist" in report
    assert "先补证据再报价" in report


def test_report_handles_unknown_content_scores_without_turning_them_into_zero():
    report = app._generate_report(
        {
            "creator_results": [
                {
                    "name": "New Creator",
                    "platform": "youtube",
                    "composite_score": 70,
                    "content_quality_score": None,
                    "content_spread_score": None,
                    "audience_match_score": 80,
                }
            ]
        },
        app.pd.DataFrame(),
    )

    assert "均质量：未知" in report
    assert "均传播：未知" in report
    assert "均受众：80.0" in report


def test_l3_data_quality_warnings_normalizes_pipeline_warnings():
    l3_data = {
        "data_quality": {
            "analysis_rows_loaded": 3,
            "unique_creators_for_scoring": 5,
            "profiles_without_l2_analysis": 2,
            "analysis_coverage_ratio": 0.6,
            "warnings": ["L2 analysis coverage incomplete"],
        }
    }

    rows_loaded, warnings = app.l3_data_quality_warnings(l3_data)
    summary = app.l3_data_quality_summary(l3_data)
    caption = app.l3_data_quality_caption(l3_data)

    assert rows_loaded == 3
    assert warnings == ["L2 analysis coverage incomplete"]
    assert summary["profiles_without_l2_analysis"] == 2
    assert "60.0%" in caption
    assert "2 profile-only" in caption

    rows_loaded, warnings = app.l3_data_quality_warnings(
        {"data_quality": {"analysis_rows_loaded": 0, "warnings": ["L2 analysis load failed"]}}
    )
    assert rows_loaded == 0
    assert warnings == ["L2 analysis load failed"]
    assert app.l3_data_quality_caption({"data_quality": {"analysis_rows_loaded": 0}}) == (
        "L2 analysis rows loaded into L3 scoring: 0"
    )

    rows_loaded, warnings = app.l3_data_quality_warnings({"data_quality": {"warnings": "single warning"}})
    assert rows_loaded is None
    assert warnings == ["single warning"]

    assert app.l3_data_quality_warnings(None) == (None, [])


def test_streamlit_pages_render_without_exceptions():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    for page in [
        "Find KOLs",
        "Overview",
        "Historical Library",
        "Discover New KOLs",
        "Similar Creators",
        "Recommended for Lumos",
        "L1 Collection",
        "L2 Analysis",
        "L3 Outreach",
    ]:
        at = AppTest.from_file(str(app_path), default_timeout=20)
        at.run()
        if page != "Find KOLs":
            at.sidebar.radio[0].set_value(page)
            at.run()
        assert not at.exception, f"{page} raised Streamlit exceptions: {at.exception}"


def test_find_kols_platform_selector_includes_youtube():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    platform = next(widget for widget in at.selectbox if widget.label == "Platform")
    assert platform.options == ["YouTube", "Instagram", "TikTok"]
    assert platform.value == "YouTube"


def test_find_kols_youtube_offline_demo_renders_shortlist():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    demo_button = next(widget for widget in at.button if widget.label == "Offline demo")
    demo_button.click()
    at.run()

    assert not at.exception
    shortlist = at.dataframe[0].value
    assert len(shortlist) == 20
    assert set(shortlist["platform"]) == {"youtube"}
    assert set(shortlist["account_type"]) == {"creator"}
    assert set(shortlist["kol_eligibility"]) == {"eligible"}
    assert "target_match_status" not in shortlist.columns
    assert all(shortlist["profile_url"].str.startswith("https://www.youtube.com/@"))
    assert any("Simulation only" in warning.value for warning in at.warning)
    assert len(at.get("download_button")) == 2


def test_find_kols_target_profile_keeps_unknown_age_visible():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.run()

    creator_type = next(widget for widget in at.multiselect if widget.label == "Creator type")
    creator_age = next(widget for widget in at.selectbox if widget.label == "Creator age")
    creator_type.set_value(["Reviewer"])
    creator_age.set_value("25-34")
    demo_button = next(widget for widget in at.button if widget.label == "Offline demo")
    demo_button.click()
    at.run()

    assert not at.exception
    shortlist = at.dataframe[0].value
    assert set(shortlist["target_match_status"]) == {"partial_match"}
    assert all(shortlist["target_match_score"] == 100.0)
    assert all(shortlist["target_evidence_coverage"] == 50.0)
    assert all(shortlist["target_unknown_fields"].str.contains("creator_age"))


def test_find_kols_renders_filtered_non_kol_audit_table():
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    at = AppTest.from_file(str(app_path), default_timeout=20)
    at.session_state["team_quick_search_result"] = {
        "rows": [
            {
                "name": "Person Creator",
                "handle": "personcreator",
                "platform": "youtube",
                "account_type": "creator",
                "account_type_confidence": 0.82,
                "kol_eligibility": "eligible",
                "evidence_type": "content",
            }
        ],
        "excluded_rows": [
            {
                "name": "Dealer Shop",
                "handle": "dealershop",
                "platform": "youtube",
                "account_type": "ibd_retailer",
                "account_type_confidence": 0.90,
                "account_type_reason": "bike shop, authorized dealer",
                "kol_eligibility": "excluded",
            }
        ],
        "source_mode": "free_public_web",
        "from_cache": False,
        "warnings": [],
    }

    at.run()

    assert not at.exception
    assert "Filtered non-KOL accounts (1)" in [expander.label for expander in at.expander]
    assert len(at.dataframe) == 2
    assert at.dataframe[1].value.iloc[0]["account_type"] == "ibd_retailer"

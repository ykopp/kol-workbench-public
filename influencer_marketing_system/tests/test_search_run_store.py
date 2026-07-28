import json
from pathlib import Path

import pytest

from influencer_marketing_system.layer1_collection.sources.youtube_source import YouTubeDataSource
from influencer_marketing_system.scripts import team_quickstart as team_quickstart_module
from influencer_marketing_system.scripts.team_quickstart import run_team_quick_search
from influencer_marketing_system.shared.search_run_store import SearchRunStore


def _finish(store: SearchRunStore, run_id: str, handles: list[str], **kwargs):
    rows = [
        {
            "platform": "instagram",
            "handle": handle,
            "profile_url": f"https://www.instagram.com/{handle}/",
        }
        for handle in handles
    ]
    return store.finish_run(
        run_id,
        status=kwargs.pop("status", "success"),
        candidate_count=len(rows),
        candidate_rows=rows,
        **kwargs,
    )


def test_search_run_lifecycle_is_bounded_atomic_and_privacy_safe(tmp_path):
    store = SearchRunStore(tmp_path / "data", max_runs=3)

    for index in range(4):
        run = store.start_run(
            platform="Instagram",
            market="North America",
            topic_summary=f"helmet review {index}",
            targeting_summary="creator_type=reviewer",
        )
        store.update_stage(run["run_id"], "searching_sources")
        _finish(
            store,
            run["run_id"],
            [f"creator-{index}"],
            source_mode="free_public_web",
            source_diagnostics={
                "error": "token=secret-value " + "/" + "Users/alice/private/file.txt"
            },
            query_diagnostics=[{"query": "site:instagram.com helmet", "status": "ok"}],
            artifact_paths={
                "csv": tmp_path / "outside" / f"private-export-{index}.csv",
                "diagnostics": tmp_path / "data" / "reports" / f"run-{index}.json",
            },
        )

    recent = store.recent_runs(limit=10)
    assert len(recent) == 3
    assert recent[0]["status"] == "success"
    assert recent[0]["current_stage"] == "completed"
    assert recent[0]["artifact_paths"]["csv"] == "private-export-3.csv"
    assert recent[0]["artifact_paths"]["diagnostics"] == "reports/run-3.json"
    assert "secret-value" not in json.dumps(recent[0])
    assert "/" + "Users/alice" not in json.dumps(recent[0])
    assert recent[0]["candidate_fingerprints"]
    assert "creator-3" not in json.dumps(recent[0])
    assert not store.path.with_suffix(".jsonl.lock").exists()


def test_search_run_diagnostics_redact_social_handles_and_urls(tmp_path):
    store = SearchRunStore(tmp_path / "data")
    run = store.start_run(
        platform="instagram",
        market="Global",
        topic_summary="cycling",
    )
    saved = store.finish_run(
        run["run_id"],
        status="partial",
        source_diagnostics={
            "error": (
                "Could not enrich @private_handle at "
                "https://www.instagram.com/private_handle/"
            )
        },
        warnings=["Profile @another_handle needs review"],
    )

    payload = json.dumps(saved)
    assert "private_handle" not in payload
    assert "another_handle" not in payload
    assert "instagram.com/private" not in payload
    assert "[SOCIAL_URL]" in payload
    assert "@[REDACTED]" in payload


def test_search_run_comparison_reports_new_repeated_and_missing(tmp_path):
    store = SearchRunStore(tmp_path / "data")
    first = store.start_run(
        platform="instagram", market="Canada", topic_summary="cycling", targeting_summary="none"
    )
    _finish(store, first["run_id"], ["alpha", "beta"])
    second = store.start_run(
        platform="instagram", market="Canada", topic_summary="cycling", targeting_summary="none"
    )
    finished = _finish(store, second["run_id"], ["beta", "gamma"])

    assert finished["comparison"] == {
        "previous_run_id": first["run_id"],
        "new_count": 1,
        "repeated_count": 1,
        "missing_count": 1,
    }
    assert store.compare_runs(second["run_id"], first["run_id"])["repeated_count"] == 1


def test_simulated_team_search_records_success_and_artifacts(tmp_path):
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="youtube",
        market="Global",
        topic="urban cycling",
        max_results=3,
        max_queries=2,
        data_root=data_root,
        output_dir=data_root / "reports" / "shortlists",
        simulate=True,
        persist_candidates=False,
    )

    record = SearchRunStore(data_root).get_run(result.run_id)
    assert record is not None
    assert record["status"] == "success"
    assert record["source_mode"] == "offline_simulation"
    assert record["candidate_count"] == 3
    assert record["excluded_count"] == 0
    assert record["finished_at"]
    assert record["artifact_paths"]["csv"].startswith("reports/shortlists/")
    assert len(record["candidate_fingerprints"]) == 3


def test_team_search_exception_is_recorded_as_failed(tmp_path):
    data_root = tmp_path / "data"

    with pytest.raises(ValueError, match="platform must be"):
        run_team_quick_search(
            platform="unsupported",
            data_root=data_root,
            output_dir=tmp_path / "exports",
            simulate=True,
        )

    records = SearchRunStore(data_root).recent_runs()
    assert len(records) == 1
    assert records[0]["status"] == "failed"
    assert records[0]["current_stage"] == "failed"
    assert records[0]["finished_at"]
    assert records[0]["error"].startswith("ValueError: platform must be")


def test_team_search_records_partial_when_one_source_query_fails(tmp_path, monkeypatch):
    calls = 0

    def fake_search(self, query, max_results):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutError("synthetic timeout")
        return [
            {
                "title": "Urban cycling helmet review",
                "url": "https://www.youtube.com/watch?v=partial-run",
                "creator": "City Review Lab",
                "creator_url": "https://www.youtube.com/@cityreviewlab",
                "query": query,
            }
        ]

    monkeypatch.setattr(YouTubeDataSource, "search", fake_search)
    monkeypatch.setattr(
        team_quickstart_module,
        "_youtube_public_web_fallback",
        lambda query, **kwargs: [],
    )
    monkeypatch.setattr(
        YouTubeDataSource,
        "fetch_public_channel_metadata",
        lambda self, profile_url: {"creator_url": profile_url},
    )
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="youtube",
        market="Global",
        topic="urban cycling",
        max_results=1,
        max_queries=2,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
    )

    record = SearchRunStore(data_root).get_run(result.run_id)
    assert record["status"] == "partial"
    assert record["candidate_count"] == 1
    assert [row["status"] for row in record["query_diagnostics"]] == ["error", "ok"]


def test_team_search_records_failed_when_all_source_queries_fail(tmp_path, monkeypatch):
    def fake_search(self, query, max_results):
        raise TimeoutError("synthetic timeout")

    monkeypatch.setattr(YouTubeDataSource, "search", fake_search)
    monkeypatch.setattr(
        team_quickstart_module,
        "_youtube_public_web_fallback",
        lambda query, **kwargs: [],
    )
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="youtube",
        market="Global",
        topic="urban cycling",
        max_results=1,
        max_queries=2,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
    )

    record = SearchRunStore(data_root).get_run(result.run_id)
    assert result.rows == []
    assert record["status"] == "failed"
    assert record["candidate_count"] == 0
    assert record["error"] == "synthetic timeout"
    assert all(row["status"] == "error" for row in record["query_diagnostics"])


def test_recent_runs_skips_corrupt_lines_and_filters(tmp_path):
    store = SearchRunStore(tmp_path / "data")
    first = store.start_run(
        platform="youtube", market="Global", topic_summary="cycling", targeting_summary="none"
    )
    _finish(store, first["run_id"], ["channel-one"])
    with store.path.open("a", encoding="utf-8") as stream:
        stream.write("not-json\n")

    assert [row["run_id"] for row in store.recent_runs(platform="youtube", status="success")] == [
        first["run_id"]
    ]
    assert store.recent_runs(platform="tiktok") == []


def test_compare_runs_requires_existing_ids(tmp_path):
    store = SearchRunStore(tmp_path / "data")
    with pytest.raises(KeyError, match="Both search run IDs"):
        store.compare_runs("missing-one", "missing-two")


def test_stale_running_search_is_marked_failed(tmp_path):
    store = SearchRunStore(tmp_path / "data")
    run = store.start_run(
        platform="instagram",
        market="Global",
        topic_summary="urban cycling",
    )
    store._update(run["run_id"], {"started_at": "2020-01-01T00:00:00+00:00"})

    assert store.expire_stale_runs(max_age_seconds=180) == 1

    record = store.get_run(run["run_id"])
    assert record["status"] == "failed"
    assert record["current_stage"] == "failed"
    assert record["finished_at"]
    assert record["error"] == "Search was interrupted before completion"

import csv
import json
from pathlib import Path

from influencer_marketing_system.scripts.team_quickstart import (
    build_team_search_queries,
    run_team_quick_search,
)


def test_team_query_builder_uses_only_requested_topics_and_budget():
    queries = build_team_search_queries(
        "instagram",
        "North America",
        "cargo bike, family cycling",
        max_queries=5,
    )

    assert len(queries) == 5
    assert all("instagram.com" in query for query in queries)
    assert any("cargo bike" in query for query in queries)
    assert any("family cycling" in query for query in queries)
    assert any('"USA" OR "Canada"' in query for query in queries)
    assert not any("Lumos helmet" in query for query in queries)


def test_offline_simulation_generates_downloadable_shortlist_without_persisting(tmp_path, monkeypatch):
    for name in ("YOUTUBE_API_KEY", "FIRECRAWL_API_KEY", "FIRECRAWL_API_URL"):
        monkeypatch.delenv(name, raising=False)

    data_root = tmp_path / "data"
    output_dir = tmp_path / "exports"
    result = run_team_quick_search(
        platform="instagram",
        market="North America",
        topic="smart bike helmet, urban cycling",
        max_results=8,
        max_queries=4,
        data_root=data_root,
        output_dir=output_dir,
        simulate=True,
        persist_candidates=False,
    )

    assert result.source_mode == "offline_simulation"
    assert len(result.rows) == 8
    assert all(row["handle"].startswith("lumos_demo_not_real_") for row in result.rows)
    assert all(row["profile_url"].startswith("https://www.instagram.com/") for row in result.rows)
    assert all(row["evidence_url"].startswith("https://www.instagram.com/reel/") for row in result.rows)
    assert all(row["evidence_type"] == "content" for row in result.rows)
    assert all(row["recommended_action"] == "verify_evidence_before_outreach" for row in result.rows)
    assert Path(result.csv_path).is_file()
    assert Path(result.tsv_path).is_file()
    assert Path(result.diagnostics_path).is_file()
    assert not (data_root / "processed" / "discovery_candidates.tsv").exists()
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["warnings"] == [
        "Simulation rows are synthetic and were not added to the discovery pool"
    ]

    with Path(result.csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
        exported = list(csv.DictReader(stream))
    assert len(exported) == 8
    assert exported[0]["discovery_mode"] == "offline_simulation"
    assert exported[0]["evidence_url"]


def test_imported_public_results_persist_creator_and_evidence(tmp_path):
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="tiktok",
        market="Canada",
        topic="winter cycling",
        max_results=5,
        max_queries=4,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        search_results=[
            {
                "title": "@canadawinterrider winter cycling review",
                "snippet": "Canada bike commuter creator testing winter safety gear.",
                "url": "https://www.tiktok.com/@canadawinterrider/video/1234567890",
                "query": "winter cycling Canada",
            }
        ],
    )

    assert len(result.rows) == 1
    assert result.rows[0]["handle"] == "canadawinterrider"
    assert result.rows[0]["evidence_url"].endswith("/video/1234567890")
    assert result.rows[0]["evidence_type"] == "content"
    assert result.warnings == []
    discovery_path = data_root / "processed" / "discovery_candidates.tsv"
    assert discovery_path.is_file()
    saved = discovery_path.read_text(encoding="utf-8")
    assert "canadawinterrider" in saved
    assert "https://www.tiktok.com/@canadawinterrider/video/1234567890" in saved

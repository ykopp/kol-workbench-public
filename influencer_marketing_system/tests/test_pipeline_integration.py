from pathlib import Path
import csv
import json

from influencer_marketing_system.layer1_collection.pipeline import L1Pipeline
from influencer_marketing_system.layer2_analysis.pipeline import L2Pipeline
from influencer_marketing_system.layer2_analysis.pipeline import main as l2_cli_main
from influencer_marketing_system.layer3_outreach.pipeline import L3Pipeline
from influencer_marketing_system.layer3_outreach.pipeline import main as l3_cli_main
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile


def _seed_portable_profiles(data_root: Path) -> None:
    DataStore(data_root=data_root).save_creator_profiles(
        [
            CreatorProfile(
                creator_id="youtube_demo_alpha",
                name="Demo Alpha",
                platform="youtube",
                profile_url="https://example.invalid/demo-alpha",
                followers=25_000,
                market="North America",
                content_categories=["Cycling review"],
                source="synthetic_test",
                confidence=0.8,
            ),
            CreatorProfile(
                creator_id="youtube_demo_beta",
                name="Demo Beta",
                platform="youtube",
                profile_url="https://example.invalid/demo-beta",
                followers=42_000,
                market="North America",
                content_categories=["Commuter lifestyle"],
                source="synthetic_test",
                confidence=0.8,
            ),
            CreatorProfile(
                creator_id="youtube_demo_macro",
                name="Demo Macro",
                platform="youtube",
                profile_url="https://example.invalid/demo-macro",
                followers=75_000,
                market="North America",
                content_categories=["Gear roundup"],
                source="synthetic_test",
                confidence=0.8,
            ),
        ]
    )


def test_brand_refresh_preserves_existing_profiles_when_seed_is_missing(tmp_path, monkeypatch):
    store = DataStore(data_root=tmp_path)
    existing = CreatorProfile(
        creator_id="instagram_existing_creator",
        name="Existing Creator",
        platform="instagram",
        profile_url="https://www.instagram.com/existing_creator/",
        source="public_search",
    )
    store.save_creator_profiles([existing])
    pipeline = L1Pipeline(data_root=tmp_path)

    monkeypatch.setattr(pipeline, "run_brand_mode", lambda: [])
    monkeypatch.setattr(pipeline, "_run_additional_platforms", lambda platforms, mode: [])
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.pipeline.build_content_metrics",
        lambda data_root: {"content_metric_count": 0, "covered_creator_count": 0},
    )

    pipeline.run(mode="brand", platforms=["youtube"])

    saved = store.load_creator_profiles()
    assert [profile.creator_id for profile in saved] == ["instagram_existing_creator"]
    summary = json.loads((tmp_path / "raw" / "collection_summary.json").read_text(encoding="utf-8"))
    assert "existing creator profiles were preserved" in summary["errors"][0]["warning"]


def test_l1_l2_l3_pipeline_uses_temp_data_root(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])

    assert (tmp_path / "processed" / "creator_profiles.tsv").exists()
    assert (tmp_path / "raw" / "content_metrics.jsonl").exists()
    assert (tmp_path / "raw" / "data_quality_summary.json").exists()

    l2_result = L2Pipeline(data_root=tmp_path).run()
    assert "error" not in l2_result
    first = l2_result["creator_results"][0]
    assert "content_quality_score" in first
    assert "score_detail" in first

    rows = DataStore(data_root=tmp_path).load_analysis_results()
    assert rows and "content_spread_score" in rows[0]

    l3_result = L3Pipeline(data_root=tmp_path).run()
    assert "error" not in l3_result
    assert (tmp_path / "candidates.db").exists()
    assert l3_result["candidates_in_db"] > 0
    assert "recommended_objective" in l3_result["recommendations"][0]


def test_l2_composite_excludes_missing_content_dimensions(tmp_path):
    store = DataStore(data_root=tmp_path)
    store.save_creator_profiles(
        [
            CreatorProfile(
                creator_id="youtube_missing_content",
                name="Missing Content",
                platform="youtube",
                followers=100_000,
                market="North America",
                content_categories=["Cycling"],
            )
        ]
    )

    row = L2Pipeline(data_root=tmp_path).run()["creator_results"][0]
    expected = round(
        (row["audience_match_score"] * 0.25 + row["skill_score"] * 0.20) / 0.45,
        2,
    )

    assert row["score_detail"]["quality_evidence_status"] == "unknown"
    assert row["score_detail"]["performance_evidence_status"] == "unknown"
    assert row["composite_score"] == expected


def test_l2_l3_cli_entrypoints_respect_data_root(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])

    assert l2_cli_main(["--data-root", str(tmp_path)]) == 0
    assert (tmp_path / "processed" / "analysis_results.json").exists()

    assert l3_cli_main(["--data-root", str(tmp_path)]) == 0
    assert (tmp_path / "processed" / "outreach_results.json").exists()
    assert (tmp_path / "candidates.db").exists()


def test_l3_pipeline_reports_bad_l2_analysis_instead_of_silently_ignoring(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])
    analysis_path = tmp_path / "processed" / "analysis_results.json"
    analysis_path.write_text("{broken", encoding="utf-8")

    result = L3Pipeline(data_root=tmp_path).run()
    saved = json.loads((tmp_path / "processed" / "outreach_results.json").read_text(encoding="utf-8"))

    assert "error" not in result
    assert result["data_quality"]["analysis_rows_loaded"] == 0
    assert "L2 analysis load failed" in result["data_quality"]["warnings"][0]
    assert saved["data_quality"]["warnings"] == result["data_quality"]["warnings"]


def test_l3_pipeline_reports_partial_l2_coverage(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])
    l2_result = L2Pipeline(data_root=tmp_path).run()
    first = l2_result["creator_results"][0]
    analysis_path = tmp_path / "processed" / "analysis_results.json"
    analysis_path.write_text(
        json.dumps({"creator_results": [first]}, ensure_ascii=False),
        encoding="utf-8",
    )

    result = L3Pipeline(data_root=tmp_path).run()
    quality = result["data_quality"]

    assert quality["analysis_rows_loaded"] == 1
    assert quality["unique_creators_for_scoring"] > 1
    assert quality["profiles_without_l2_analysis"] == quality["unique_creators_for_scoring"] - 1
    assert quality["analysis_coverage_ratio"] < 1
    assert any("L2 analysis coverage incomplete" in warning for warning in quality["warnings"])


def test_l3_pipeline_keeps_all_unique_profiles_in_candidate_pool(tmp_path):
    profiles = [
        CreatorProfile(
            creator_id=f"youtube_bulk_{idx:03d}",
            name=f"Bulk Creator {idx:03d}",
            platform="youtube",
            profile_url=f"https://www.youtube.com/@bulk{idx:03d}",
            followers=10_000 + idx,
            market="North America",
            content_categories=["Cycling review"],
        )
        for idx in range(55)
    ]
    DataStore(data_root=tmp_path).save_creator_profiles(profiles)

    result = L3Pipeline(data_root=tmp_path).run()

    assert result["unique_after_dedup"] == 55
    assert result["candidates_in_db"] == 55
    assert len(result["recommendations"]) == 55


def test_l3_pipeline_removes_stale_unworked_candidates(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])
    L2Pipeline(data_root=tmp_path).run()

    from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

    db = CandidateDB(db_path=tmp_path / "candidates.db")
    db.upsert(
        {
            "creator_id": "stale_unworked",
            "name": "Stale Unworked",
            "platform": "youtube",
            "outreach_status": "candidate",
        }
    )
    db.upsert(
        {
            "creator_id": "stale_contacted",
            "name": "Stale Contacted",
            "platform": "youtube",
            "outreach_status": "candidate",
        }
    )
    assert db.update_status("stale_contacted", "contacted", "preserve active outreach") is True

    result = L3Pipeline(data_root=tmp_path).run()

    assert result["data_quality"]["stale_unworked_candidates_removed"] == 1
    assert db.get("stale_unworked") is None
    assert db.get("stale_contacted")["outreach_status"] == "contacted"


def test_l1_pipeline_applies_follower_range_to_saved_output(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(
        mode="brand",
        platforms=["youtube"],
        follower_min=10_000,
        follower_max=50_000,
    )

    summary = json.loads((tmp_path / "raw" / "collection_summary.json").read_text(encoding="utf-8"))
    rows = DataStore(data_root=tmp_path).load_creator_profiles()

    assert summary["filters"] == {"follower_min": 10000, "follower_max": 50000}
    assert rows
    for row in rows:
        if row.followers is not None:
            assert 10_000 <= row.followers <= 50_000


def test_l1_pipeline_dedupes_same_creator_id_before_url(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(
        mode="brand",
        platforms=["youtube"],
        follower_min=10_000,
        follower_max=50_000,
    )

    rows = DataStore(data_root=tmp_path).load_creator_profiles()
    ids = [row.creator_id for row in rows]

    assert len(ids) == len(set(ids))


def test_l1_instagram_session_missing_writes_diagnostics(tmp_path, monkeypatch):
    from influencer_marketing_system.shared.models import CreatorProfile

    def fake_skill_profiles(self, platform="instagram", market="North America", max_results=100):
        return [
            CreatorProfile(
                creator_id="instagram_cityrider",
                name="@cityrider",
                handle="cityrider",
                platform="instagram",
                profile_url="https://www.instagram.com/cityrider/",
                source="skill_kol_discovery:test",
                confidence=0.55,
                market="North America / Needs Review",
            )
        ]

    def fake_live_profiles(self, platform="instagram", market="North America", queries=None, max_results=40):
        self.last_query_diagnostics = [
            {
                "index": 1,
                "query": queries[0] if queries else "",
                "search_result_count": 0,
                "candidate_key_count": 0,
                "status": "ok",
            }
        ]
        return []

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        fake_skill_profiles,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.instagram_session_enrichment.InstagramSessionEnrichmentSource.has_session",
        lambda self: False,
    )

    L1Pipeline(data_root=tmp_path, instagram_session_enrich=True).run(mode="brand", platforms=["instagram"])

    diagnostics = json.loads((tmp_path / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8"))
    quality = json.loads((tmp_path / "raw" / "instagram_discovery_quality_summary.json").read_text(encoding="utf-8"))
    with (tmp_path / "raw" / "instagram_discovery_candidate_examples.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        example_rows = list(csv.DictReader(f))
    with (tmp_path / "raw" / "instagram_discovery_search_queries.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        query_rows = list(csv.DictReader(f))
    with (tmp_path / "raw" / "instagram_discovery_query_diagnostics.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        query_diagnostic_rows = list(csv.DictReader(f))

    assert diagnostics["source_attempts"]["skill_kol_discovery"]["candidate_count"] == 1
    assert diagnostics["source_attempts"]["live_web_kol_discovery"]["candidate_count"] == 0
    assert diagnostics["source_attempts"]["live_web_kol_discovery"]["query_count"] == 12
    assert diagnostics["source_attempts"]["live_web_kol_discovery"]["max_results"] == 40
    assert diagnostics["source_attempts"]["live_web_kol_discovery"]["queries_with_candidates"] == 0
    assert diagnostics["query_diagnostics"][0]["candidate_key_count"] == 0
    assert len(diagnostics["search_queries"]) == 12
    assert diagnostics["search_queries"][0]["source"] == "live_web_kol_discovery"
    assert diagnostics["candidate_examples"][0]["name"] == "@cityrider"
    assert diagnostics["candidate_examples"][0]["source"] == "skill_kol_discovery"
    assert example_rows[0]["name"] == "@cityrider"
    assert example_rows[0]["source"] == "skill_kol_discovery"
    assert len(query_rows) == 12
    assert query_rows[0]["source"] == "live_web_kol_discovery"
    assert query_diagnostic_rows[0]["candidate_key_count"] == "0"
    assert "instagram playwright session login state missing" in diagnostics["warnings"]
    assert quality["diagnostics"]["warnings"] == diagnostics["warnings"]


def test_l1_instagram_imports_search_results_file_into_main_pipeline(tmp_path, monkeypatch):
    search_file = tmp_path / "ig_search_results.csv"
    search_file.write_text(
        "title,snippet,url,query\n"
        "North America bike commuter,Urban cyclist creator,https://www.instagram.com/citycommuterdaily/,site:instagram.com bike commuter\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        lambda self, platform="instagram", market="North America", max_results=100: [],
    )

    def fake_live_profiles(self, platform="instagram", market="North America", queries=None, max_results=40):
        self.last_query_diagnostics = []
        return []

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )

    L1Pipeline(
        data_root=tmp_path,
        instagram_live_max_queries=0,
        instagram_search_results_file=search_file,
    ).run(mode="brand", platforms=["instagram"])

    rows = DataStore(data_root=tmp_path).load_creator_profiles()
    diagnostics = json.loads((tmp_path / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8"))

    assert any(row.handle == "citycommuterdaily" for row in rows)
    attempt = diagnostics["source_attempts"][f"search_results_file:{search_file.name}"]
    assert attempt["row_count"] == 1
    assert attempt["candidate_count"] == 1
    assert diagnostics["search_results_files"][0]["path"] == str(search_file)


def test_l1_instagram_search_results_file_reports_missing_columns(tmp_path, monkeypatch):
    bad_search_file = tmp_path / "bad_ig_search_results.csv"
    bad_search_file.write_text(
        "title,url\n"
        "North America bike commuter,https://www.instagram.com/citycommuterdaily/\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        lambda self, platform="instagram", market="North America", max_results=100: [],
    )

    def fake_live_profiles(self, platform="instagram", market="North America", queries=None, max_results=40):
        self.last_query_diagnostics = []
        return []

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )

    L1Pipeline(
        data_root=tmp_path,
        instagram_live_max_queries=0,
        instagram_search_results_file=bad_search_file,
    ).run(mode="brand", platforms=["instagram"])

    diagnostics = json.loads((tmp_path / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8"))
    attempt = diagnostics["source_attempts"]["instagram_search_results_file"]

    assert attempt["status"] == "error"
    assert attempt["path"] == str(bad_search_file)
    assert "missing required columns" in attempt["error"]


def test_l1_tiktok_imports_public_search_results_into_main_pipeline(tmp_path, monkeypatch):
    search_file = tmp_path / "tiktok_search_results.csv"
    search_file.write_text(
        "title,snippet,url,query\n"
        "North America bike commuter,Cycling helmet review,https://www.tiktok.com/@cityride/video/1234567890,site:tiktok.com/@ bike commuter\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        lambda self, platform="tiktok", market="North America", max_results=100: [],
    )

    def fake_live_profiles(self, platform="tiktok", market="North America", queries=None, max_results=40):
        self.last_query_diagnostics = []
        return []

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )

    L1Pipeline(
        data_root=tmp_path,
        tiktok_live_max_queries=0,
        tiktok_search_results_file=search_file,
    ).run(mode="brand", platforms=["tiktok"])

    rows = DataStore(data_root=tmp_path).load_creator_profiles()
    diagnostics = json.loads((tmp_path / "raw" / "tiktok_discovery_diagnostics.json").read_text(encoding="utf-8"))
    quality = json.loads((tmp_path / "raw" / "tiktok_discovery_quality_summary.json").read_text(encoding="utf-8"))

    assert any(row.handle == "cityride" for row in rows)
    assert any(row.profile_url == "https://www.tiktok.com/@cityride" for row in rows)
    attempt = diagnostics["source_attempts"][f"search_results_file:{search_file.name}"]
    assert attempt["candidate_count"] == 1
    assert diagnostics["search_results_files"][0]["path"] == str(search_file)
    assert quality["candidate_count"] == 1
    assert "complete internal search index" in diagnostics["warnings"][0]


def test_l1_instagram_firecrawl_skips_cleanly_when_unconfigured(tmp_path, monkeypatch):
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.delenv("FIRECRAWL_API_URL", raising=False)
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        lambda self, platform="instagram", market="North America", max_results=100: [],
    )

    def fake_live_profiles(self, platform="instagram", market="North America", queries=None, max_results=40):
        self.last_query_diagnostics = []
        return []

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )

    L1Pipeline(
        data_root=tmp_path,
        instagram_live_max_queries=1,
        instagram_firecrawl=True,
    ).run(mode="brand", platforms=["instagram"])

    diagnostics = json.loads((tmp_path / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8"))
    attempt = diagnostics["source_attempts"]["firecrawl_kol_discovery"]

    assert attempt["status"] == "skipped"
    assert "Firecrawl skipped" in diagnostics["warnings"][0]
    assert any(row["source"] == "firecrawl_kol_discovery" for row in diagnostics["search_queries"])


def test_l1_instagram_session_max_profiles_limits_attempts(tmp_path, monkeypatch):
    from influencer_marketing_system.shared.models import CreatorProfile

    def fake_skill_profiles(self, platform="instagram", market="North America", max_results=100):
        return [
            CreatorProfile(
                creator_id=f"instagram_creator_{idx}",
                name=f"@creator{idx}",
                handle=f"creator{idx}",
                platform="instagram",
                profile_url=f"https://www.instagram.com/creator{idx}/",
                source="skill_kol_discovery:test",
                confidence=0.55,
                market="North America / Needs Review",
            )
            for idx in range(3)
        ]

    def fake_live_profiles(self, platform="instagram", market="North America", queries=None, max_results=40):
        return []

    def fake_has_session(self):
        return True

    def fake_fetch_profile_keep_open(self, profile_url, timeout_ms=10000):
        handle = profile_url.rstrip("/").split("/")[-1]
        return CreatorProfile(
            creator_id=f"ig_{handle}",
            name=handle,
            handle=f"@{handle}",
            platform="instagram",
            profile_url=profile_url,
            followers=12_345,
            source="instagram_playwright_session",
            confidence=0.78,
            observed_or_inferred="Observed",
        )

    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery.SkillKOLDiscoverySource.discover_profiles",
        fake_skill_profiles,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery.LiveWebKOLDiscoverySource.discover_profiles",
        fake_live_profiles,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.instagram_session_enrichment.InstagramSessionEnrichmentSource.has_session",
        fake_has_session,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.instagram_source.InstagramDataSource.fetch_profile_keep_open",
        fake_fetch_profile_keep_open,
    )
    monkeypatch.setattr(
        "influencer_marketing_system.layer1_collection.sources.instagram_source.InstagramDataSource._close_browser",
        lambda self: None,
    )

    L1Pipeline(
        data_root=tmp_path,
        instagram_session_enrich=True,
        instagram_session_max_profiles=2,
    ).run(mode="brand", platforms=["instagram"])

    diagnostics = json.loads((tmp_path / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8"))
    summary = diagnostics["enrichment"]["playwright_session"]

    assert summary["attempted"] == 2
    assert summary["enriched"] == 2
    assert summary["skipped"] == 1

import csv
import json
import subprocess
import time
from pathlib import Path

import pytest

from influencer_marketing_system.scripts.team_quickstart import (
    build_ego_browser_queries,
    build_team_search_queries,
    run_team_quick_search,
)
from influencer_marketing_system.scripts import team_quickstart as team_quickstart_module
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import (
    InstagramFreeEnrichmentSource,
)
from influencer_marketing_system.layer1_collection.sources.ego_browser_kol_discovery import (
    EgoBrowserKOLDiscoverySource,
)
from influencer_marketing_system.layer1_collection.sources.instagram_opencli import (
    InstagramOpenCLISource,
)
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import (
    LiveWebKOLDiscoverySource,
)
from influencer_marketing_system.layer1_collection.sources.youtube_source import YouTubeDataSource
from influencer_marketing_system.layer1_collection.sources import youtube_source
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.search_run_store import SearchRunStore


def test_youtube_adapter_returns_video_and_channel_metadata(monkeypatch):
    search_item = {
        "title": "Bike helmet review",
        "description": "Independent reviewer tests a commuter helmet.",
        "webpage_url": "https://www.youtube.com/watch?v=video-one",
        "channel": "City Rider",
        "channel_url": "https://www.youtube.com/channel/UC123",
        "uploader_id": "@cityrider",
        "uploader_url": "https://www.youtube.com/@cityrider",
        "view_count": 15000,
        "duration": 420,
    }
    channel_item = {
        "channel": "City Rider",
        "description": "Independent cycling creator and reviewer.",
        "channel_follower_count": 23000,
        "uploader_id": "@cityrider",
        "uploader_url": "https://www.youtube.com/@cityrider",
        "channel_url": "https://www.youtube.com/channel/UC123",
    }

    def fake_run(cmd, **kwargs):
        payload = search_item if "--dump-json" in cmd else channel_item
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(payload) + "\n", stderr="")

    monkeypatch.setattr(youtube_source.subprocess, "run", fake_run)

    results = youtube_source._yt_search("bike helmet review", limit=1)
    metadata = youtube_source._yt_channel_metadata("https://www.youtube.com/@cityrider")

    assert results[0]["snippet"].startswith("Independent reviewer")
    assert results[0]["creator_url"] == "https://www.youtube.com/@cityrider"
    assert results[0]["creator_handle"] == "@cityrider"
    assert results[0]["views"] == 15000
    assert metadata["followers"] == 23000
    assert metadata["description"].startswith("Independent cycling creator")


def test_youtube_adapter_surfaces_bounded_search_timeout(monkeypatch):
    captured = {}

    def fake_run(cmd, **kwargs):
        captured.update(kwargs)
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(youtube_source.subprocess, "run", fake_run)

    with pytest.raises(TimeoutError, match="timed out after 3 seconds"):
        youtube_source._yt_search("bike helmet review", limit=1, timeout_sec=3)

    assert captured["timeout"] == 3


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
    assert all('"USA" OR "Canada"' in query for query in queries)
    assert not any("Lumos helmet" in query for query in queries)


def test_ego_browser_queries_relax_boolean_syntax_but_keep_topic_and_market():
    queries = build_ego_browser_queries(
        "instagram",
        "United States",
        "urban cycling safety creator",
        max_queries=2,
    )

    assert queries[0] == "site:instagram.com urban cycling creator USA"
    assert all('"' not in query and "(" not in query for query in queries)


def test_single_topic_search_queries_are_unique():
    queries = build_team_search_queries(
        "instagram",
        "United States",
        "urban cycling",
        max_queries=4,
    )

    assert len(queries) == len(set(queries))


def test_youtube_query_builder_uses_native_search_terms_and_market():
    queries = build_team_search_queries(
        "youtube",
        "North America",
        "cargo bike, family cycling",
        max_queries=5,
    )

    assert len(queries) == 5
    assert all("site:" not in query for query in queries)
    assert any("cargo bike" in query for query in queries)
    assert any("family cycling" in query for query in queries)
    assert any("North America USA Canada" in query for query in queries)


def test_family_riding_queries_keep_user_topic_and_add_cycling_aliases():
    queries = build_team_search_queries(
        "youtube",
        "United States",
        "family riding",
        max_queries=4,
        targeting={"creator_types": ["reviewer", "commuter", "athlete"]},
    )

    assert "family riding" in queries[0]
    assert any("family biking" in query for query in queries)
    assert any("family cycling" in query for query in queries)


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
    assert all(row["account_type"] == "creator" for row in result.rows)
    assert all(row["kol_eligibility"] == "eligible" for row in result.rows)
    assert result.excluded_rows == []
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


def test_shortlist_artifact_names_are_unique_within_same_second(tmp_path):
    common = {
        "platform": "tiktok",
        "market": "Global",
        "topic": "helmet review",
        "max_results": 1,
        "data_root": tmp_path / "data",
        "output_dir": tmp_path / "exports",
        "persist_candidates": False,
    }
    first = run_team_quick_search(
        search_results=[
            {
                "title": "@firstcreator helmet review",
                "snippet": "Independent creator helmet review",
                "url": "https://www.tiktok.com/@firstcreator/video/1",
            }
        ],
        **common,
    )
    second = run_team_quick_search(
        search_results=[
            {
                "title": "@secondcreator helmet review",
                "snippet": "Independent creator helmet review",
                "url": "https://www.tiktok.com/@secondcreator/video/2",
            }
        ],
        **common,
    )

    assert first.csv_path != second.csv_path
    assert first.tsv_path != second.tsv_path
    assert first.diagnostics_path != second.diagnostics_path
    with Path(first.csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream))[0]["handle"] == "firstcreator"


def test_tiktok_video_author_overrides_mismatched_search_snippet_handle(tmp_path):
    result = run_team_quick_search(
        platform="tiktok",
        market="North America",
        topic="bike helmet review",
        max_results=5,
        max_queries=4,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        search_results=[
            {
                "title": "@wrongaccount reviews a smart bike helmet",
                "snippet": "Featured creator @wrongaccount tests cycling safety gear.",
                "url": "https://www.tiktok.com/@actualcreator/video/1234567890",
                "query": "bike helmet review creator",
            }
        ],
    )

    assert len(result.rows) == 1
    assert result.rows[0]["handle"] == "actualcreator"
    assert result.rows[0]["profile_url"] == "https://www.tiktok.com/@actualcreator"
    assert result.rows[0]["evidence_url"].startswith(
        "https://www.tiktok.com/@actualcreator/video/"
    )
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["diagnostics"]["evidence_author_mismatch_filtered_count"] == 0


def test_live_instagram_enrichment_moves_newly_identified_ibd_to_excluded(
    tmp_path,
    monkeypatch,
):
    profile = CreatorProfile(
        creator_id="instagram_bicicletta_cc",
        name="@bicicletta.cc",
        handle="bicicletta.cc",
        platform="instagram",
        profile_url="https://www.instagram.com/bicicletta.cc/",
        account_type="unknown",
        kol_eligibility="needs_review",
        source="live_web_search",
    )

    def fake_discover(self, **kwargs):
        self.last_evidence_links = {profile.creator_id: [profile.profile_url]}
        self.last_excluded_profiles = []
        self.last_query_diagnostics = []
        return [profile]

    def fake_enrich(self, profiles):
        profiles = list(profiles)
        profiles[0].name = "BICI | CANADA'S BIKE STORE"
        profiles[0].account_type = "ibd_retailer"
        profiles[0].account_type_confidence = 0.86
        profiles[0].account_type_reason = "bike store"
        profiles[0].kol_eligibility = "excluded"
        self.last_summary = {"attempted": 1, "enriched": 1}
        return profiles

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", fake_discover)
    monkeypatch.setattr(InstagramFreeEnrichmentSource, "enrich_profiles_public", fake_enrich)

    result = run_team_quick_search(
        platform="instagram",
        market="North America",
        topic="cycling creator",
        max_results=5,
        max_queries=1,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
    )

    assert result.rows == []
    assert len(result.excluded_rows) == 1
    assert result.excluded_rows[0]["account_type"] == "ibd_retailer"
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["diagnostics"]["instagram_public_metadata"][
        "newly_excluded_non_kol_count"
    ] == 1


def test_unknown_identity_is_kept_out_of_primary_kol_shortlist(tmp_path):
    result = run_team_quick_search(
        platform="instagram",
        market="United States",
        topic="family riding",
        max_results=5,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        search_results=[
            {
                "title": "Weekend Wheels family riding",
                "snippet": "Photos and updates about riding together.",
                "url": "https://www.instagram.com/weekendwheels/",
            }
        ],
    )

    assert result.rows == []
    assert [row["handle"] for row in result.review_rows] == ["weekendwheels"]
    assert result.review_rows[0]["account_type"] == "unknown"
    assert result.review_rows[0]["kol_eligibility"] == "needs_review"
    with Path(result.csv_path).open("r", encoding="utf-8-sig", newline="") as stream:
        assert list(csv.DictReader(stream)) == []


def test_youtube_timeout_uses_free_public_web_fallback(tmp_path, monkeypatch):
    def timeout_search(self, query, max_results):
        raise TimeoutError("YouTube search timed out after 12 seconds")

    monkeypatch.setattr(YouTubeDataSource, "search", timeout_search)
    monkeypatch.setattr(
        team_quickstart_module,
        "_youtube_public_web_fallback",
        lambda query, **kwargs: [
            {
                "title": "Family Cycling Lab - YouTube",
                "snippet": "Independent cycling creator with family biking reviews.",
                "url": "https://www.youtube.com/@familycyclinglab",
                "creator_url": "https://www.youtube.com/@familycyclinglab",
                "creator": "Family Cycling Lab",
                "creator_handle": "@familycyclinglab",
            }
        ],
    )
    monkeypatch.setattr(
        YouTubeDataSource,
        "fetch_public_channel_metadata",
        lambda self, profile_url: {
            "name": "Family Cycling Lab",
            "description": "Independent cycling creator with family biking reviews.",
            "followers": 12000,
            "creator_handle": "@familycyclinglab",
            "creator_url": profile_url,
        },
    )

    result = run_team_quick_search(
        platform="youtube",
        market="United States",
        topic="family riding",
        max_results=1,
        max_queries=1,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
    )

    assert [row["handle"] for row in result.rows] == ["familycyclinglab"]
    assert result.rows[0]["evidence_type"] == "profile_only"
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    query_diagnostic = diagnostics["diagnostics"]["query_diagnostics"][0]
    assert query_diagnostic["status"] == "fallback_ok"
    assert query_diagnostic["source"] == "youtube_public_web_fallback"


def test_quick_search_filters_ibd_and_media_but_keeps_auditable_classification(tmp_path):
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="instagram",
        market="North America",
        topic="helmet review",
        max_results=10,
        max_queries=4,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        search_results=[
            {
                "title": "Helmet review by @cityrider",
                "snippet": "Independent cycling creator and product reviewer in Toronto.",
                "url": "https://www.instagram.com/cityrider/",
                "query": "helmet review",
            },
            {
                "title": "Downtown Bicycle Shop helmet review",
                "snippet": "Local bike shop, authorized dealer, bicycle sales and service, and store hours.",
                "url": "https://www.instagram.com/downtownbicycleshop/",
                "query": "helmet review",
            },
            {
                "title": "BikeRadar helmet review",
                "snippet": "Cycling news from the editorial team.",
                "url": "https://www.instagram.com/bikeradar/",
                "query": "helmet review",
            },
        ],
    )

    assert [row["handle"] for row in result.rows] == ["cityrider"]
    assert result.rows[0]["account_type"] == "creator"
    assert result.rows[0]["kol_eligibility"] == "eligible"
    assert {row["account_type"] for row in result.excluded_rows} == {
        "ibd_retailer",
        "media_publisher",
    }
    assert all(row["kol_eligibility"] == "excluded" for row in result.excluded_rows)
    assert any("Filtered 2 non-KOL accounts" in warning for warning in result.warnings)

    saved = (data_root / "processed" / "discovery_candidates.tsv").read_text(encoding="utf-8")
    assert "cityrider" in saved
    assert "downtownbicycleshop" not in saved
    assert "bikeradar" not in saved
    assert "account_type" in saved

    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["excluded_non_kol_count"] == 2
    assert len(diagnostics["excluded_rows"]) == 2


def test_youtube_simulation_generates_channel_and_video_evidence(tmp_path):
    result = run_team_quick_search(
        platform="youtube",
        market="North America",
        topic="smart bike helmet, urban cycling",
        max_results=8,
        max_queries=4,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        simulate=True,
        persist_candidates=False,
    )

    assert len(result.rows) == 8
    assert all(row["platform"] == "youtube" for row in result.rows)
    assert all(row["profile_url"].startswith("https://www.youtube.com/@lumos_demo_not_real_") for row in result.rows)
    assert all(row["evidence_url"].startswith("https://www.youtube.com/watch?v=DEMO_NOT_REAL_") for row in result.rows)
    assert all(row["evidence_type"] == "content" for row in result.rows)
    assert all(row["account_type"] == "creator" for row in result.rows)
    assert result.warnings == ["Simulation rows are synthetic and were not added to the discovery pool"]


def test_imported_youtube_results_deduplicate_channel_and_persist_video_evidence(tmp_path):
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="youtube",
        market="North America",
        topic="cargo bike",
        max_results=5,
        max_queries=4,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        search_results=[
            {
                "title": "Cargo bike helmet safety review",
                "url": "https://www.youtube.com/watch?v=review-one",
                "creator": "City Cycling Lab",
                "creator_url": "https://www.youtube.com/@citycyclinglab",
                "query": "cargo bike review",
            },
            {
                "title": "Family cargo bike commute test",
                "url": "https://youtu.be/review-two",
                "creator": "City Cycling Lab",
                "creator_url": "https://www.youtube.com/@citycyclinglab",
                "query": "cargo bike creator",
            },
        ],
    )

    assert len(result.rows) == 1
    assert result.rows[0]["name"] == "City Cycling Lab"
    assert result.rows[0]["handle"] == "citycyclinglab"
    assert result.rows[0]["profile_url"] == "https://www.youtube.com/@citycyclinglab"
    assert result.rows[0]["evidence_type"] == "content"
    assert result.rows[0]["market"] == "North America / Needs Review"
    saved = (data_root / "processed" / "discovery_candidates.tsv").read_text(encoding="utf-8")
    assert "youtube_citycyclinglab" in saved
    assert "https://www.youtube.com/watch?v=review-one" in saved


def test_live_youtube_branch_uses_free_search_adapter(tmp_path, monkeypatch):
    calls = []

    def fake_search(self, query, max_results):
        calls.append((query, max_results))
        return [
            {
                "title": "Urban cycling helmet review",
                "url": "https://www.youtube.com/watch?v=public-result",
                "creator": "Everyday Bike Lab",
                "creator_url": "https://www.youtube.com/@everydaybikelab",
                "query": query,
            }
        ]

    def fake_channel_metadata(self, profile_url):
        return {
            "description": "Independent cycling creator and product reviewer.",
            "followers": 12000,
            "creator_handle": "@everydaybikelab",
            "creator_url": profile_url,
        }

    monkeypatch.setattr(YouTubeDataSource, "search", fake_search)
    monkeypatch.setattr(YouTubeDataSource, "fetch_public_channel_metadata", fake_channel_metadata)
    result = run_team_quick_search(
        platform="youtube",
        market="Global",
        topic="urban cycling",
        max_results=1,
        max_queries=3,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
    )

    assert len(calls) == 1
    assert calls[0][1] == 1
    assert len(result.rows) == 1
    assert result.rows[0]["handle"] == "everydaybikelab"
    assert result.rows[0]["account_type"] == "creator"
    assert result.rows[0]["followers"] == 12000
    assert result.rows[0]["evidence_url"].endswith("watch?v=public-result")
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["diagnostics"]["query_diagnostics"][0]["status"] == "ok"


def test_live_search_time_budget_returns_partial_results_and_stops_queries(
    tmp_path,
    monkeypatch,
):
    calls = []
    progress_events = []

    def slow_search(self, query, max_results):
        calls.append(query)
        time.sleep(0.12)
        return [
            {
                "title": "Urban cycling helmet review",
                "url": "https://www.youtube.com/watch?v=bounded-result",
                "creator": "Bounded Bike Lab",
                "creator_url": "https://www.youtube.com/@boundedbikelab",
                "query": query,
            }
        ]

    monkeypatch.setattr(YouTubeDataSource, "search", slow_search)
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
        max_results=5,
        max_queries=3,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
        search_time_budget_sec=0.1,
        progress_callback=progress_events.append,
    )

    record = SearchRunStore(data_root).get_run(result.run_id)
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))

    assert len(calls) == 1
    assert len(result.rows) == 1
    assert progress_events[0]["index"] == 1
    assert record["status"] == "partial"
    assert record["source_diagnostics"]["time_budget_exhausted"] is True
    assert diagnostics["diagnostics"]["time_budget_exhausted"] is True
    assert any("time limit" in warning for warning in result.warnings)


def test_empty_or_failed_live_search_is_not_cached(tmp_path, monkeypatch):
    def no_results(self, **kwargs):
        self.last_evidence_links = {}
        self.last_excluded_profiles = []
        self.last_query_diagnostics = [
            {
                "index": 1,
                "query": kwargs["queries"][0],
                "status": "error",
                "error": "network unavailable",
            }
        ]
        return []

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", no_results)
    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="tiktok",
        market="Global",
        topic="urban cycling",
        max_results=5,
        max_queries=2,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        persist_candidates=False,
    )

    cache_dir = data_root / "raw" / "quick_search_cache"
    assert result.rows == []
    assert not list(cache_dir.glob("*.json")) if cache_dir.exists() else True


def test_successful_live_search_is_cached_and_reused(tmp_path, monkeypatch):
    calls = 0

    def one_result(self, **kwargs):
        nonlocal calls
        calls += 1
        profile = CreatorProfile(
            creator_id="tiktok_cachedcreator",
            name="Cached Creator",
            handle="cachedcreator",
            platform="tiktok",
                profile_url="https://www.tiktok.com/@cachedcreator",
                market="Global",
                confidence=0.7,
                account_type="creator",
                account_type_confidence=0.82,
                account_type_reason="explicit creator identity",
                kol_eligibility="eligible",
            )
        self.last_evidence_links = {
            profile.creator_id: ["https://www.tiktok.com/@cachedcreator/video/123"]
        }
        self.last_excluded_profiles = []
        self.last_query_diagnostics = [
            {
                "index": 1,
                "query": kwargs["queries"][0],
                "status": "ok",
                "search_result_count": 1,
            }
        ]
        return [profile]

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", one_result)
    data_root = tmp_path / "data"
    common = {
        "platform": "tiktok",
        "market": "Global",
        "topic": "urban cycling",
        "max_results": 5,
        "max_queries": 2,
        "data_root": data_root,
        "output_dir": tmp_path / "exports",
        "persist_candidates": False,
    }
    first = run_team_quick_search(**common)
    second = run_team_quick_search(**common)

    assert calls == 1
    assert len(first.rows) == 1
    assert second.from_cache is True
    assert second.rows[0]["handle"] == "cachedcreator"


def test_instagram_opencli_profile_enrichment_survives_search_endpoint_failure(
    tmp_path,
    monkeypatch,
):
    def public_result(self, **kwargs):
        profile = CreatorProfile(
            creator_id="instagram_commuterjane",
            name="@commuterjane",
            handle="commuterjane",
            platform="instagram",
            profile_url="https://www.instagram.com/commuterjane",
            market="Needs Review",
            content_categories=["urban cycling"],
            confidence=0.64,
            account_type="creator",
            account_type_confidence=0.82,
            account_type_reason="explicit creator identity",
            kol_eligibility="eligible",
            source="public_web",
        )
        self.last_evidence_links = {
            profile.creator_id: ["https://www.instagram.com/commuterjane"]
        }
        self.last_excluded_profiles = []
        self.last_query_diagnostics = [
            {"index": 1, "query": kwargs["queries"][0], "status": "ok"}
        ]
        self.last_budget_exhausted = False
        return [profile]

    def opencli_search(self, **kwargs):
        self.last_summary = {
            "provider": "instagram_agent_reach_opencli",
            "status": "error",
            "query_diagnostics": [
                {
                    "query": "urban cycling",
                    "status": "error",
                    "error_code": "schema_drift_or_login_response",
                }
            ],
        }
        return [], {}

    def opencli_enrich(self, profiles, **kwargs):
        rows = list(profiles)
        rows[0].followers = 18000
        rows[0].source += "+instagram_agent_reach_opencli"
        rows[0].confidence = 0.82
        self.last_summary["profile_enrichment"] = {
            "attempted": 1,
            "enriched": 1,
            "recent_signals_are_content_evidence": False,
        }
        return rows

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", public_result)
    monkeypatch.setattr(InstagramOpenCLISource, "is_installed", staticmethod(lambda: True))
    monkeypatch.setattr(InstagramOpenCLISource, "discover_profiles", opencli_search)
    monkeypatch.setattr(InstagramOpenCLISource, "enrich_profiles", opencli_enrich)

    def no_public_enrichment(self, profiles):
        self.last_summary = {"attempted": 0, "enriched": 0}
        return list(profiles)

    monkeypatch.setattr(
        InstagramFreeEnrichmentSource,
        "enrich_profiles_public",
        no_public_enrichment,
    )

    data_root = tmp_path / "data"
    result = run_team_quick_search(
        platform="instagram",
        market="North America",
        topic="urban cycling",
        max_results=5,
        max_queries=2,
        data_root=data_root,
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
        use_opencli_instagram=True,
    )
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    record = SearchRunStore(data_root).get_run(result.run_id)

    assert len(result.rows) == 1
    assert result.rows[0]["followers"] == 18000
    assert result.rows[0]["evidence_type"] == "profile_only"
    assert result.source_mode == "agent_reach_opencli+free_public_web"
    assert record["status"] == "partial"
    assert diagnostics["diagnostics"]["instagram_opencli"]["status"] == "error"
    assert any("public web fallback" in warning for warning in result.warnings)


def test_insufficient_public_results_use_ego_browser_fallback(tmp_path, monkeypatch):
    browser_calls = []

    def no_public_results(self, **kwargs):
        self.last_evidence_links = {}
        self.last_excluded_profiles = []
        self.last_query_diagnostics = [
            {
                "index": 1,
                "query": kwargs["queries"][0],
                "status": "no_results",
                "search_result_count": 0,
                "candidate_key_count": 0,
            }
        ]
        self.last_budget_exhausted = False
        return []

    def browser_results(self, **kwargs):
        browser_calls.append(kwargs)
        profile = CreatorProfile(
            creator_id="instagram_cityfallback",
            name="City Fallback",
            handle="cityfallback",
            platform="instagram",
            profile_url="https://www.instagram.com/cityfallback/",
            bio="Independent urban cycling creator",
            content_categories=["urban cycling"],
            confidence=0.64,
            account_type="creator",
            account_type_confidence=0.82,
            account_type_reason="explicit creator identity",
            kol_eligibility="eligible",
            source="ego_browser_google",
        )
        self.last_summary = {
            "provider": "ego_browser_google",
            "status": "ok",
            "candidate_count": 1,
        }
        self.last_query_diagnostics = [
            {"index": 1, "query": kwargs["queries"][0], "status": "ok"}
        ]
        self.last_evidence_links = {
            profile.creator_id: ["https://www.instagram.com/cityfallback/"]
        }
        self.last_excluded_profiles = []
        return [profile]

    def no_enrichment(self, profiles):
        self.last_summary = {"attempted": 0, "enriched": 0}
        return list(profiles)

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", no_public_results)
    monkeypatch.setattr(EgoBrowserKOLDiscoverySource, "is_installed", staticmethod(lambda: True))
    monkeypatch.setattr(EgoBrowserKOLDiscoverySource, "discover_profiles", browser_results)
    monkeypatch.setattr(
        InstagramFreeEnrichmentSource,
        "enrich_profiles_public",
        no_enrichment,
    )

    result = run_team_quick_search(
        platform="instagram",
        market="North America",
        topic="urban cycling",
        max_results=10,
        max_queries=2,
        data_root=tmp_path / "data",
        output_dir=tmp_path / "exports",
        persist_candidates=False,
        cache_hours=0,
        use_ego_browser_fallback=True,
    )

    assert [row["handle"] for row in result.rows] == ["cityfallback"]
    assert "ego_browser" in result.source_mode
    assert browser_calls[0]["queries"][0] == "site:instagram.com urban cycling creator USA Canada"
    diagnostics = json.loads(Path(result.diagnostics_path).read_text(encoding="utf-8"))
    assert diagnostics["diagnostics"]["ego_browser"]["status"] == "ok"

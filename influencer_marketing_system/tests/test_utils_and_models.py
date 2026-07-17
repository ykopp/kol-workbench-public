from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import normalize_url, parse_compact_number, read_jsonl, write_json, write_tsv
from influencer_marketing_system.scripts.import_content_metrics import (
    _find_creator_id,
    _load_profile_id_map,
    build_content_metrics,
    parse_published_at,
)
from datetime import datetime


INTEGRATED_METRICS_FILE = "lumos_kol_koc_integrated_metrics_2026-05-12.json"


def test_parse_compact_number_handles_common_units():
    assert parse_compact_number("1.2K") == 1200
    assert parse_compact_number("3M subscribers") == 3_000_000
    assert parse_compact_number("5.5万") == 55_000


def test_normalize_url_strips_tracking_but_keeps_youtube_video_id():
    assert (
        normalize_url("https://www.youtube.com/watch?v=abc123&utm_source=x")
        == "https://www.youtube.com/watch?v=abc123"
    )


def test_creator_profile_round_trips_list_fields():
    profile = CreatorProfile(
        creator_id="creator_1",
        name="Creator One",
        content_categories=["Review", "Commuter lifestyle"],
        collab_brand_list=["Lumos", "Unit 1"],
    )

    loaded = CreatorProfile.from_dict(profile.to_dict())

    assert loaded.content_categories == ["Review", "Commuter lifestyle"]
    assert loaded.collab_brand_list == ["Lumos", "Unit 1"]


def test_content_metric_serializes_evidence_fields():
    metric = ContentMetric(
        content_id="c1",
        creator_id="creator_1",
        title="Helmet Review",
        source_file="source.json",
        data_quality_flags=["missing_published_at"],
    )

    assert metric.to_dict()["source_file"] == "source.json"
    assert metric.to_dict()["data_quality_flags"] == ["missing_published_at"]


def test_parse_published_at_normalizes_relative_dates():
    now = datetime(2026, 6, 11, 12, 0, 0)

    assert parse_published_at("1个月前", now=now) == "2026-05-12"
    assert parse_published_at("5年前", now=now) == "2021-06-12"
    assert parse_published_at("2 weeks ago", now=now) == "2026-05-28"
    assert parse_published_at("2026/06/01", now=now) == "2026-06-01"


def _write_profiles(data_root, rows):
    write_tsv(
        data_root / "processed" / "creator_profiles.tsv",
        rows,
        fieldnames=["creator_id", "name", "platform"],
    )


def _write_integrated_rows(kol_pr_dir, rows):
    write_json(kol_pr_dir / INTEGRATED_METRICS_FILE, rows)


def _content_row(name, platform="YouTube"):
    return {
        "创作者名称": name,
        "平台": platform,
        "最近5条内容标题": "Best e-bike helmet review",
        "最近5条内容URL": "https://www.youtube.com/watch?v=abc123",
        "最近5条播放量": "1.2K",
        "最近5条发布时间": "2026-06-01",
        "视频/内容类型": "Review",
    }


def test_build_content_metrics_prefers_source_platform_profile_for_duplicate_names(tmp_path):
    data_root = tmp_path / "data"
    kol_pr_dir = tmp_path / "KOL_PR"
    _write_profiles(
        data_root,
        [
            {"creator_id": "youtube_city_rider", "name": "City Rider", "platform": "youtube"},
            {"creator_id": "instagram_city_rider", "name": "City Rider", "platform": "instagram"},
        ],
    )
    _write_integrated_rows(kol_pr_dir, [_content_row("City Rider")])

    summary = build_content_metrics(data_root=data_root, kol_pr_dir=kol_pr_dir)

    metrics = read_jsonl(data_root / "raw" / "content_metrics.jsonl")
    assert summary["covered_creator_count"] == 1
    assert len(metrics) == 1
    assert metrics[0]["platform"] == "youtube"
    assert metrics[0]["creator_id"] == "youtube_city_rider"
    assert not metrics[0]["creator_id"].startswith("instagram_")


def test_build_content_metrics_uses_source_platform_safe_id_without_profile_match(tmp_path):
    data_root = tmp_path / "data"
    kol_pr_dir = tmp_path / "KOL_PR"
    _write_profiles(
        data_root,
        [
            {"creator_id": "instagram_city_rider", "name": "City Rider", "platform": "instagram"},
        ],
    )
    _write_integrated_rows(kol_pr_dir, [_content_row("City Rider")])

    build_content_metrics(data_root=data_root, kol_pr_dir=kol_pr_dir)

    metrics = read_jsonl(data_root / "raw" / "content_metrics.jsonl")
    assert metrics[0]["platform"] == "youtube"
    assert metrics[0]["creator_id"] == "youtube_city_rider"
    assert not metrics[0]["creator_id"].startswith("instagram_")


def test_find_creator_id_constrains_fuzzy_match_to_preferred_platform(tmp_path):
    data_root = tmp_path / "data"
    _write_profiles(
        data_root,
        [
            {"creator_id": "youtube_city_rider_reviews", "name": "City Rider Reviews", "platform": "youtube"},
            {"creator_id": "instagram_city_rider", "name": "City Rider", "platform": "instagram"},
        ],
    )

    profile_id_map = _load_profile_id_map(data_root)

    assert _find_creator_id("City Rider", profile_id_map, preferred_platform="youtube") == "youtube_city_rider_reviews"

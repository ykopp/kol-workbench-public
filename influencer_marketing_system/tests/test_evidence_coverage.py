import json
from datetime import datetime

from influencer_marketing_system.scripts.health_check import run_health_check
from influencer_marketing_system.scripts.import_content_metrics import (
    build_content_metrics,
    build_data_quality_summary,
    content_evidence_key,
    normalize_content_url,
)
from influencer_marketing_system.scripts.import_last30days_evidence import import_last30days_evidence
from influencer_marketing_system.shared.utils import read_jsonl


def _write_profiles(data_root):
    processed = data_root / "processed"
    processed.mkdir(parents=True)
    processed.joinpath("creator_profiles.tsv").write_text(
        "creator_id\tname\tplatform\n"
        "youtube_city_rider\tCity Rider\tyoutube\n"
        "instagram_city_rider\tCity Rider IG\tinstagram\n"
        "tiktok_city_rider\tCity Rider TT\ttiktok\n",
        encoding="utf-8",
    )


def _write_historical_source(kol_pr_dir):
    kol_pr_dir.mkdir()
    kol_pr_dir.joinpath("lumos_kol_koc_integrated_metrics_2026-05-12.json").write_text(
        json.dumps(
            [
                {
                    "创作者名称": "City Rider",
                    "Platform": "YouTube",
                    "最近5条内容标题": "Lumos historic review",
                    "最近5条内容URL": "https://www.youtube.com/watch?utm_source=archive&v=keep-video-id&feature=share",
                    "最近5条播放量": "1.2K",
                    "最近5条发布时间": "2026-07-10",
                    "视频/内容类型": "Review",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _write_last30days_source(path):
    payload = {
        "topic": "Lumos evidence",
        "items_by_source": {
            "youtube": [
                {
                    "item_id": "same-video-new-source-id",
                    "source": "youtube",
                    "creator_id": "youtube_city_rider",
                    "author": "City Rider",
                    "title": "Duplicate search result",
                    "url": "https://www.youtube.com/watch?v=keep-video-id&utm_campaign=search",
                    "published_at": "2026-07-10",
                    "engagement": {"views": 1200, "likes": 80, "comments": 4},
                    "date_confidence": "high",
                }
            ],
            "instagram": [
                {
                    "item_id": "ig-old",
                    "source": "instagram",
                    "creator_id": "instagram_city_rider",
                    "author": "City Rider IG",
                    "title": "Old commute reel",
                    "url": "https://www.instagram.com/reel/old-evidence/?utm_source=search",
                    "published_at": "2026-01-01",
                    "engagement": {"comments": 2},
                    "date_confidence": "low",
                },
                {
                    "item_id": "ig-missing",
                    "source": "instagram",
                    "creator_id": "instagram_city_rider",
                    "author": "City Rider IG",
                    "title": "Unpublished evidence",
                    "url": "https://www.instagram.com/reel/missing-evidence/",
                    "published_at": None,
                    "engagement": {},
                    "date_confidence": "low",
                },
            ],
        },
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_evidence_contract_is_idempotent_and_reports_platform_coverage(tmp_path):
    data_root = tmp_path / "data"
    _write_profiles(data_root)
    kol_pr_dir = tmp_path / "kol_pr"
    _write_historical_source(kol_pr_dir)

    first_historical = build_content_metrics(data_root, kol_pr_dir)
    second_historical = build_content_metrics(data_root, kol_pr_dir)
    assert first_historical["historical_import"]["appended_count"] == 1
    assert second_historical["historical_import"]["skipped_duplicate_count"] == 1

    source_path = tmp_path / "last30days.json"
    _write_last30days_source(source_path)
    first_import = import_last30days_evidence(source_path, data_root)
    second_import = import_last30days_evidence(source_path, data_root)
    assert first_import["appended_count"] == 2
    assert second_import["appended_count"] == 0
    assert second_import["skipped_duplicate_count"] == 3

    rows = read_jsonl(data_root / "raw" / "content_metrics.jsonl")
    assert len(rows) == 3
    assert normalize_content_url("https://www.youtube.com/watch?utm_source=archive&v=keep-video-id") == (
        "https://www.youtube.com/watch?v=keep-video-id"
    )
    assert content_evidence_key(rows[0]).startswith("url:https://www.youtube.com/watch?v=keep-video-id")

    quality = build_data_quality_summary(data_root, now=datetime(2026, 7, 12, 12, 0, 0))
    youtube = quality["platforms"]["youtube"]
    instagram = quality["platforms"]["instagram"]
    tiktok = quality["platforms"]["tiktok"]
    assert youtube["creator_count"] == 1
    assert youtube["evidence_coverage_ratio"] == 1.0
    assert youtube["recent_90_day_evidence_count"] == 1
    assert instagram["recent_90_day_evidence_count"] == 0
    assert instagram["missing_published_at_count"] == 1
    assert instagram["missing_views_count"] == 2
    assert instagram["missing_likes_count"] == 2
    assert instagram["low_confidence_count"] == 2
    assert tiktok["creator_count"] == 1
    assert tiktok["evidence_coverage_ratio"] == 0.0

    health = run_health_check(data_root)
    assert health["platform_evidence_coverage"]["youtube"]["creators_without_content_evidence"] == 0
    assert health["platform_evidence_coverage"]["instagram"]["creators_without_content_evidence"] == 0
    assert health["platform_evidence_coverage"]["tiktok"]["creators_without_content_evidence"] == 1
    assert any("Tiktok coverage gap" in warning and "budget decision risk" in warning for warning in health["warnings"])

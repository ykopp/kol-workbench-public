import json
import os
import sqlite3
import time

from influencer_marketing_system.layer1_collection.pipeline import L1Pipeline
from influencer_marketing_system.layer2_analysis.pipeline import L2Pipeline
from influencer_marketing_system.layer3_outreach.pipeline import L3Pipeline
from influencer_marketing_system.scripts.health_check import main as health_check_main
from influencer_marketing_system.scripts.health_check import run_health_check
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile


def _seed_portable_profiles(tmp_path):
    DataStore(data_root=tmp_path).save_creator_profiles(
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
        ]
    )


def _write_minimal_health_artifacts(tmp_path, profile_count=1, platforms=None, covered_indices=None):
    raw = tmp_path / "raw"
    processed = tmp_path / "processed"
    raw.mkdir()
    processed.mkdir()

    platforms = platforms or ["youtube"] * profile_count
    covered_indices = covered_indices if covered_indices is not None else range(profile_count)
    profile_rows = [
        {
            "creator_id": f"{platforms[idx]}_creator_{idx}",
            "name": f"Creator {idx}",
            "handle": "",
            "platform": platforms[idx],
            "profile_url": f"https://{platforms[idx]}.com/@creator{idx}",
            "followers": "1000",
            "total_posts": "",
            "market": "North America",
            "content_categories": "Review",
            "bio": "",
            "contact_info": "",
            "is_brand_collab": "False",
            "brand_relationship": "none",
            "collab_brand_list": "",
            "collected_at": "2026-06-01T00:00:00",
            "source": "test",
            "confidence": "0.9",
            "observed_or_inferred": "Observed",
        }
        for idx in range(profile_count)
    ]
    headers = list(profile_rows[0].keys())
    (processed / "creator_profiles.tsv").write_text(
        "\t".join(headers)
        + "\n"
        + "\n".join("\t".join(row[h] for h in headers) for row in profile_rows)
        + "\n",
        encoding="utf-8",
    )
    covered_rows = [profile_rows[idx] for idx in covered_indices]
    (raw / "content_metrics.jsonl").write_text(
        "\n".join(
            json.dumps({"creator_id": row["creator_id"], "content_id": f"cm_{idx}", "platform": row["platform"]})
            for idx, row in enumerate(covered_rows)
        )
        + "\n",
        encoding="utf-8",
    )
    (raw / "data_quality_summary.json").write_text(
        json.dumps(
            {
                "missing_views_pct": 0,
                "content_metric_count": len(covered_rows),
                "covered_creator_count": len({row["creator_id"] for row in covered_rows}),
            }
        ),
        encoding="utf-8",
    )

    l2_rows = [
        {
            "creator_id": row["creator_id"],
            "content_quality_score": 80,
            "content_spread_score": 70,
            "audience_match_score": 75,
            "skill_score": 60,
            "composite_score": 72,
            "score_detail": {},
            "scoring_confidence": 0.8,
            "evidence_links": [],
        }
        for row in profile_rows
    ]
    (processed / "analysis_results.json").write_text(
        json.dumps({"creator_results": l2_rows}),
        encoding="utf-8",
    )

    recommendations = [
        {
            "creator_id": row["creator_id"],
            "cooperation_score": 82,
            "objective_scores": {},
            "recommended_objective": "awareness",
            "scoring_confidence": 0.8,
            "evidence_links": [],
            "budget_range_usd": "$100-$300",
            "data_quality_notes": "",
        }
        for row in profile_rows
    ]
    (processed / "outreach_results.json").write_text(
        json.dumps(
            {
                "total_profiles": profile_count,
                "data_quality": {"analysis_coverage_ratio": 1.0, "analysis_rows_loaded": profile_count},
                "recommendations": recommendations,
            }
        ),
        encoding="utf-8",
    )

    conn = sqlite3.connect(tmp_path / "candidates.db")
    conn.execute("CREATE TABLE candidates (creator_id TEXT, outreach_status TEXT)")
    conn.executemany(
        "INSERT INTO candidates (creator_id, outreach_status) VALUES (?, ?)",
        [(row["creator_id"], "candidate") for row in profile_rows],
    )
    conn.commit()
    conn.close()


def test_health_check_passes_complete_temp_pipeline(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])
    L2Pipeline(data_root=tmp_path).run()
    L3Pipeline(data_root=tmp_path).run()

    summary = run_health_check(tmp_path)

    assert summary["ok"] is True
    assert summary["l3_data_quality"]["analysis_coverage_ratio"] == 1.0
    assert summary["stale_unworked_candidates"] == []
    assert health_check_main(["--data-root", str(tmp_path)]) == 0


def test_health_check_fails_missing_l3_data_quality(tmp_path):
    _seed_portable_profiles(tmp_path)
    L1Pipeline(data_root=tmp_path).run(mode="brand", platforms=["youtube"])
    L2Pipeline(data_root=tmp_path).run()
    L3Pipeline(data_root=tmp_path).run()

    path = tmp_path / "processed" / "outreach_results.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("data_quality", None)
    path.write_text(json.dumps(data), encoding="utf-8")

    summary = run_health_check(tmp_path)

    assert summary["ok"] is False
    assert "outreach_results.json missing data_quality" in summary["issues"]
    assert health_check_main(["--data-root", str(tmp_path), "--json"]) == 1


def test_health_check_flags_stale_l2_and_l3_after_profile_refresh(tmp_path):
    _write_minimal_health_artifacts(tmp_path, profile_count=1)

    profiles_path = tmp_path / "processed" / "creator_profiles.tsv"
    with profiles_path.open("a", encoding="utf-8") as handle:
        handle.write(
            "youtube_new_creator\tNew Creator\t\tyoutube\thttps://youtube.com/@new\t1000\t\t"
            "North America\tReview\t\t\tFalse\tnone\t\t2026-06-02T00:00:00\ttest\t0.9\tObserved\n"
        )
    now = time.time()
    os.utime(tmp_path / "processed" / "analysis_results.json", (now, now))
    os.utime(tmp_path / "processed" / "outreach_results.json", (now, now))
    os.utime(profiles_path, (now + 10, now + 10))

    summary = run_health_check(tmp_path)

    assert summary["ok"] is False
    assert summary["creator_profile_count"] == 2
    assert "analysis_results.json creator_results count (1) does not match creator_profiles.tsv count (2); rerun L2" in summary["issues"]
    assert "outreach_results.json was generated from 1 profiles but creator_profiles.tsv has 2; rerun L3" in summary["issues"]
    assert "analysis_results.json is older than creator_profiles.tsv; rerun L2 after the latest profile refresh" in summary["warnings"]
    assert "outreach_results.json is older than creator_profiles.tsv; rerun L3 after the latest profile refresh" in summary["warnings"]


def test_health_check_flags_content_metric_platform_mismatches(tmp_path):
    _write_minimal_health_artifacts(tmp_path, profile_count=1)

    metrics_path = tmp_path / "raw" / "content_metrics.jsonl"
    with metrics_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(
                {
                    "creator_id": "instagram_bad_match",
                    "content_id": "cm_bad_match",
                    "platform": "youtube",
                }
            )
            + "\n"
        )

    summary = run_health_check(tmp_path)

    assert summary["ok"] is False
    assert "content_metrics.jsonl has 1 platform/creator_id mismatches" in summary["issues"][0]
    mismatch_summary = summary["content_metric_platform_mismatches"]
    assert mismatch_summary["count"] == 1
    assert mismatch_summary["examples"][0]["creator_id"] == "instagram_bad_match"
    assert mismatch_summary["examples"][0]["expected_platform"] == "instagram"


def test_health_check_warns_on_low_evidence_coverage_without_failing(tmp_path):
    _write_minimal_health_artifacts(
        tmp_path,
        profile_count=4,
        platforms=["youtube", "instagram", "instagram", "tiktok"],
        covered_indices=[0],
    )

    summary = run_health_check(tmp_path)

    assert summary["ok"] is True
    assert summary["creator_profile_count"] == 4
    assert summary["content_metric_covered_creator_count"] == 1
    assert summary["evidence_coverage_ratio"] == 0.25
    assert summary["creators_without_content_evidence"] == 3
    assert summary["platform_counts"] == {"instagram": 2, "tiktok": 1, "youtube": 1}
    assert summary["content_evidence_platform_counts"] == {"youtube": 1}
    assert any("critically low" in warning for warning in summary["warnings"])
    assert any(
        "Instagram coverage gap" in action
        and "free search" in action
        and "Firecrawl" in action
        and "login-state" in action
        for action in summary["recommended_actions"]
    )

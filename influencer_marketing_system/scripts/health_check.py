#!/usr/bin/env python3
"""Health checks for Lumos influencer marketing pipeline artifacts."""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


REQUIRED_L2_FIELDS = {
    "creator_id",
    "content_quality_score",
    "content_spread_score",
    "audience_match_score",
    "skill_score",
    "composite_score",
    "score_detail",
    "scoring_confidence",
    "evidence_links",
}

REQUIRED_L3_FIELDS = {
    "creator_id",
    "cooperation_score",
    "objective_scores",
    "recommended_objective",
    "scoring_confidence",
    "evidence_links",
    "budget_range_usd",
    "data_quality_notes",
}

CREATOR_ID_PLATFORM_PREFIXES = {
    "youtube_": "youtube",
    "yt_": "youtube",
    "instagram_": "instagram",
    "ig_": "instagram",
    "tiktok_": "tiktok",
    "tt_": "tiktok",
    "reddit_": "reddit",
}


def _load_json(path: Path) -> tuple[Any | None, str]:
    try:
        return json.loads(path.read_text(encoding="utf-8")), ""
    except Exception as exc:
        return None, str(exc)


def _load_tsv_rows(path: Path) -> tuple[list[dict[str, str]], str]:
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle, delimiter="\t")), ""
    except Exception as exc:
        return [], str(exc)


def _mtime_iso(path: Path) -> str | None:
    if not path.exists():
        return None
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat()


def _is_older_than(source: Path, derived: Path) -> bool:
    return source.exists() and derived.exists() and derived.stat().st_mtime + 1 < source.stat().st_mtime


def _append_stale_mtime_warning(
    *,
    source: Path,
    derived: Path,
    derived_name: str,
    source_name: str,
    rerun_step: str,
    warnings: list[str],
) -> None:
    if _is_older_than(source, derived):
        warnings.append(
            f"{derived_name} is older than {source_name}; rerun {rerun_step} after the latest profile refresh"
        )


def _normalize_platform(value: Any) -> str:
    platform = str(value or "").strip().lower()
    aliases = {
        "yt": "youtube",
        "ig": "instagram",
        "tt": "tiktok",
    }
    return aliases.get(platform, platform)


def _platform_from_creator_id(creator_id: Any) -> str:
    text = str(creator_id or "").strip().lower()
    for prefix, platform in CREATOR_ID_PLATFORM_PREFIXES.items():
        if text.startswith(prefix):
            return platform
    return ""


def _sorted_counts(counts: dict[str, int]) -> dict[str, int]:
    return {key: counts[key] for key in sorted(counts)}


def _platform_counts_from_profiles(rows: list[dict[str, str]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        platform = _normalize_platform(row.get("platform")) or _platform_from_creator_id(row.get("creator_id")) or "unknown"
        counts[platform] = counts.get(platform, 0) + 1
    return _sorted_counts(counts)


def _profile_ids_by_platform(rows: list[dict[str, str]]) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for row in rows:
        creator_id = str(row.get("creator_id") or "").strip().lower()
        platform = _normalize_platform(row.get("platform")) or _platform_from_creator_id(creator_id) or "unknown"
        if creator_id:
            result.setdefault(platform, set()).add(creator_id)
    return result


def _published_within_90_days(value: Any, cutoff: datetime) -> bool:
    try:
        published = datetime.fromisoformat(str(value or "").replace("Z", "+00:00")).date()
    except ValueError:
        return False
    return published >= cutoff.date()


def _missing_metric_value(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _content_metrics_diagnostics(
    path: Path,
    limit: int = 10,
) -> dict[str, Any]:
    mismatch_count = 0
    examples: list[dict[str, Any]] = []
    parse_errors: list[str] = []
    breakdown: dict[str, int] = {}
    covered_creator_ids: set[str] = set()
    evidence_creator_ids_by_platform: dict[str, set[str]] = {}
    platform_quality: dict[str, dict[str, Any]] = {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=90)

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception as exc:
        return {
            "platform_mismatches": {"count": 0, "examples": [], "breakdown": {}},
            "parse_errors": [str(exc)],
            "covered_creator_count": 0,
            "content_evidence_platform_counts": {},
            "content_evidence_creator_ids_by_platform": {},
            "content_evidence_platform_quality": {},
        }

    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception as exc:
            parse_errors.append(f"line {line_no}: {str(exc)[:120]}")
            continue

        platform = _normalize_platform(row.get("platform"))
        creator_id = str(row.get("creator_id", "")).strip()
        creator_id_key = creator_id.lower()
        expected_platform = _platform_from_creator_id(creator_id_key)
        evidence_platform = platform or expected_platform or "unknown"
        quality = platform_quality.setdefault(
            evidence_platform,
            {
                "content_metric_count": 0,
                "creator_ids": set(),
                "recent_90_day_evidence_count": 0,
                "missing_published_at_count": 0,
                "missing_views_count": 0,
                "missing_likes_count": 0,
                "low_confidence_count": 0,
            },
        )
        quality["content_metric_count"] += 1
        if creator_id_key:
            covered_creator_ids.add(creator_id_key)
            evidence_creator_ids_by_platform.setdefault(evidence_platform, set()).add(creator_id_key)
            quality["creator_ids"].add(creator_id_key)
        if _published_within_90_days(row.get("published_at"), cutoff):
            quality["recent_90_day_evidence_count"] += 1
        else:
            quality["missing_published_at_count"] += 1
        if _missing_metric_value(row.get("views")):
            quality["missing_views_count"] += 1
        if _missing_metric_value(row.get("likes")):
            quality["missing_likes_count"] += 1
        try:
            low_confidence = float(row.get("confidence") or 0) < 0.7
        except (TypeError, ValueError):
            low_confidence = True
        if low_confidence:
            quality["low_confidence_count"] += 1
        if platform and expected_platform and platform != expected_platform:
            mismatch_count += 1
            breakdown_key = f"platform={platform}/creator_id_prefix={expected_platform}"
            breakdown[breakdown_key] = breakdown.get(breakdown_key, 0) + 1
            if len(examples) < limit:
                examples.append(
                    {
                        "line": line_no,
                        "creator_id": row.get("creator_id", ""),
                        "platform": row.get("platform", ""),
                        "expected_platform": expected_platform,
                        "content_id": row.get("content_id", ""),
                    }
                )

    return {
        "platform_mismatches": {
            "count": mismatch_count,
            "examples": examples,
            "breakdown": _sorted_counts(breakdown),
        },
        "parse_errors": parse_errors,
        "covered_creator_count": len(covered_creator_ids),
        "content_evidence_platform_counts": _sorted_counts(
            {platform: len(ids) for platform, ids in evidence_creator_ids_by_platform.items()}
        ),
        "content_evidence_creator_ids_by_platform": evidence_creator_ids_by_platform,
        "content_evidence_platform_quality": {
            platform: {
                key: value
                for key, value in quality.items()
                if key != "creator_ids"
            }
            | {"evidence_creator_count": len(quality["creator_ids"])}
            for platform, quality in sorted(platform_quality.items())
        },
    }


def _coverage_warning(covered_creator_count: int, profile_count: int, ratio: float) -> str | None:
    pct = ratio * 100
    if ratio < 0.3:
        return (
            "content evidence coverage is critically low: "
            f"{covered_creator_count}/{profile_count} creators ({pct:.1f}%); L2/L3 accuracy risk remains high"
        )
    if ratio < 0.5:
        return (
            "content evidence coverage is below 50%: "
            f"{covered_creator_count}/{profile_count} creators ({pct:.1f}%); accuracy risk remains"
        )
    return None


def _recommended_evidence_actions(
    *,
    evidence_coverage_ratio: float | None,
    platform_counts: dict[str, int],
    content_evidence_platform_counts: dict[str, int],
) -> list[str]:
    actions: list[str] = []
    if evidence_coverage_ratio is not None and evidence_coverage_ratio < 0.5:
        actions.append(
            "Prioritize free-search evidence refresh for creators without content metrics before using L2/L3 scores for budget decisions."
        )

    coverage_gaps = []
    for platform, total in platform_counts.items():
        covered = content_evidence_platform_counts.get(platform, 0)
        missing = max(total - covered, 0)
        if missing:
            coverage_gaps.append((platform, missing, total))

    for platform, missing, total in sorted(coverage_gaps, key=lambda item: (-item[1], item[0])):
        if platform in {"instagram", "tiktok"}:
            actions.append(
                f"{platform.title()} coverage gap: {missing}/{total} creators lack content evidence; "
                "this is a budget decision risk. Use free search, approved login-state evidence, or CSV/JSON imports only; "
                "Firecrawl may search public web evidence but must not scrape logged-in Instagram/TikTok pages."
            )
        elif platform == "unknown":
            actions.append(
                "Unknown-platform coverage gap: normalize creator profile platforms, then refresh free-search evidence and re-import content metrics."
            )
        else:
            label = platform.title()
            actions.append(
                f"{label} coverage gap: refresh free-search evidence for {missing}/{total} creators and re-import content metrics."
            )

    return actions


def run_health_check(data_root: Path) -> dict[str, Any]:
    data_root = Path(data_root)
    raw = data_root / "raw"
    processed = data_root / "processed"
    issues: list[str] = []
    warnings: list[str] = []

    paths = {
        "creator_profiles": processed / "creator_profiles.tsv",
        "content_metrics": raw / "content_metrics.jsonl",
        "data_quality": raw / "data_quality_summary.json",
        "analysis_results": processed / "analysis_results.json",
        "outreach_results": processed / "outreach_results.json",
        "candidate_db": data_root / "candidates.db",
    }
    exists = {key: path.exists() for key, path in paths.items()}
    for key, ok in exists.items():
        if not ok:
            issues.append(f"missing artifact: {key} ({paths[key]})")

    summary: dict[str, Any] = {
        "data_root": str(data_root),
        "artifacts": exists,
        "artifact_mtimes": {key: _mtime_iso(path) for key, path in paths.items()},
        "issues": issues,
        "warnings": warnings,
    }

    profile_count: int | None = None
    platform_counts: dict[str, int] = {}
    profile_creator_ids_by_platform: dict[str, set[str]] = {}
    content_metric_covered_creator_count: int | None = None
    content_metric_covered_creator_count_from_metrics: int | None = None
    content_evidence_platform_counts: dict[str, int] = {}
    content_evidence_creator_ids_by_platform: dict[str, set[str]] = {}
    content_evidence_platform_quality: dict[str, dict[str, Any]] = {}
    if paths["creator_profiles"].exists():
        profile_rows, error = _load_tsv_rows(paths["creator_profiles"])
        if error:
            issues.append(f"creator_profiles.tsv parse failed: {error[:180]}")
        else:
            profile_count = len(profile_rows)
            platform_counts = _platform_counts_from_profiles(profile_rows)
            profile_creator_ids_by_platform = _profile_ids_by_platform(profile_rows)
            summary["creator_profile_count"] = profile_count
            summary["platform_counts"] = platform_counts

    if paths["content_metrics"].exists():
        content_metrics_diagnostics = _content_metrics_diagnostics(paths["content_metrics"])
        mismatch_summary = content_metrics_diagnostics["platform_mismatches"]
        mismatch_count = mismatch_summary["count"]
        examples = mismatch_summary["examples"]
        mismatch_breakdown = mismatch_summary["breakdown"]
        parse_errors = content_metrics_diagnostics["parse_errors"]
        content_metric_covered_creator_count_from_metrics = content_metrics_diagnostics["covered_creator_count"]
        content_evidence_platform_counts = content_metrics_diagnostics["content_evidence_platform_counts"]
        content_evidence_creator_ids_by_platform = content_metrics_diagnostics["content_evidence_creator_ids_by_platform"]
        content_evidence_platform_quality = content_metrics_diagnostics["content_evidence_platform_quality"]
        summary["content_metric_platform_mismatches"] = mismatch_summary
        summary["content_evidence_platform_counts"] = content_evidence_platform_counts
        summary["content_evidence_platform_quality"] = content_evidence_platform_quality
        if parse_errors:
            issues.append(f"content_metrics.jsonl parse failed: {'; '.join(parse_errors[:3])}")
        if mismatch_count:
            example_text = ""
            if examples:
                first = examples[0]
                example_text = (
                    f" (example line {first['line']}: platform={first['platform']} "
                    f"creator_id={first['creator_id']})"
                )
            instagram_youtube_count = mismatch_breakdown.get("platform=youtube/creator_id_prefix=instagram", 0)
            instagram_youtube_text = (
                f"; includes {instagram_youtube_count} rows where platform=youtube but creator_id starts with instagram_"
                if instagram_youtube_count
                else ""
            )
            issues.append(
                "content_metrics.jsonl has "
                f"{mismatch_count} platform/creator_id mismatches{example_text}{instagram_youtube_text}"
            )

    if paths["data_quality"].exists():
        data_quality, error = _load_json(paths["data_quality"])
        if error:
            issues.append(f"data_quality_summary.json parse failed: {error[:180]}")
        else:
            summary["data_quality"] = data_quality
            covered_creator_count = data_quality.get("covered_creator_count")
            if isinstance(covered_creator_count, (int, float)):
                content_metric_covered_creator_count = int(covered_creator_count)
            if data_quality.get("missing_views_pct", 0) > 30:
                warnings.append("content metrics missing_views_pct is above 30%")

    if content_metric_covered_creator_count is None:
        content_metric_covered_creator_count = content_metric_covered_creator_count_from_metrics
    if content_metric_covered_creator_count is not None:
        summary["content_metric_covered_creator_count"] = content_metric_covered_creator_count

    platform_evidence_coverage: dict[str, dict[str, Any]] = {}
    for platform in sorted(set(platform_counts) | set(content_evidence_platform_counts)):
        profile_ids = profile_creator_ids_by_platform.get(platform, set())
        evidence_ids = content_evidence_creator_ids_by_platform.get(platform, set())
        creator_count = platform_counts.get(platform, len(evidence_ids))
        covered_creator_count = len(profile_ids & evidence_ids) if profile_ids else len(evidence_ids)
        missing_creator_count = max(creator_count - covered_creator_count, 0)
        quality = content_evidence_platform_quality.get(platform, {})
        platform_evidence_coverage[platform] = {
            "creator_count": creator_count,
            "covered_creator_count": covered_creator_count,
            "creators_without_content_evidence": missing_creator_count,
            "evidence_coverage_ratio": round(covered_creator_count / creator_count, 4) if creator_count else None,
            "content_metric_count": quality.get("content_metric_count", 0),
            "recent_90_day_evidence_count": quality.get("recent_90_day_evidence_count", 0),
            "missing_published_at_count": quality.get("missing_published_at_count", 0),
            "missing_views_count": quality.get("missing_views_count", 0),
            "missing_likes_count": quality.get("missing_likes_count", 0),
            "low_confidence_count": quality.get("low_confidence_count", 0),
        }
        if missing_creator_count:
            warning = (
                f"{platform.title()} coverage gap: {missing_creator_count}/{creator_count} creators lack content evidence"
            )
            if platform in {"instagram", "tiktok"}:
                warning += "; budget decision risk until public, login-state, or CSV/JSON evidence is imported"
            warnings.append(warning)
    if platform_evidence_coverage:
        summary["platform_evidence_coverage"] = platform_evidence_coverage
        summary["platform_coverage_gaps"] = {
            platform: values["creators_without_content_evidence"]
            for platform, values in platform_evidence_coverage.items()
        }

    if profile_count is not None and content_metric_covered_creator_count is not None:
        creators_without_content_evidence = max(profile_count - content_metric_covered_creator_count, 0)
        evidence_coverage_ratio = (
            round(content_metric_covered_creator_count / profile_count, 4)
            if profile_count
            else None
        )
        summary["evidence_coverage_ratio"] = evidence_coverage_ratio
        summary["creators_without_content_evidence"] = creators_without_content_evidence
        if evidence_coverage_ratio is not None:
            warning = _coverage_warning(content_metric_covered_creator_count, profile_count, evidence_coverage_ratio)
            if warning:
                warnings.append(warning)
        summary["recommended_actions"] = _recommended_evidence_actions(
            evidence_coverage_ratio=evidence_coverage_ratio,
            platform_counts=platform_counts,
            content_evidence_platform_counts=content_evidence_platform_counts,
        )

    l2_result_count: int | None = None
    if paths["analysis_results"].exists():
        _append_stale_mtime_warning(
            source=paths["creator_profiles"],
            derived=paths["analysis_results"],
            derived_name="analysis_results.json",
            source_name="creator_profiles.tsv",
            rerun_step="L2",
            warnings=warnings,
        )
        analysis, error = _load_json(paths["analysis_results"])
        if error:
            issues.append(f"analysis_results.json parse failed: {error[:180]}")
        else:
            if isinstance(analysis, list):
                rows = analysis
            else:
                rows = analysis.get("creator_results", []) if isinstance(analysis, dict) else []
            l2_result_count = len(rows)
            summary["l2_creator_results"] = l2_result_count
            if not rows:
                issues.append("analysis_results.json has no creator_results")
            else:
                missing = sorted(REQUIRED_L2_FIELDS - set(rows[0].keys()))
                if missing:
                    issues.append(f"L2 first creator_result missing fields: {', '.join(missing)}")
            if profile_count is not None and l2_result_count != profile_count:
                issues.append(
                    "analysis_results.json creator_results count "
                    f"({l2_result_count}) does not match creator_profiles.tsv count ({profile_count}); rerun L2"
                )

    recommendations: list[dict[str, Any]] = []
    if paths["outreach_results"].exists():
        _append_stale_mtime_warning(
            source=paths["creator_profiles"],
            derived=paths["outreach_results"],
            derived_name="outreach_results.json",
            source_name="creator_profiles.tsv",
            rerun_step="L3",
            warnings=warnings,
        )
        _append_stale_mtime_warning(
            source=paths["analysis_results"],
            derived=paths["outreach_results"],
            derived_name="outreach_results.json",
            source_name="analysis_results.json",
            rerun_step="L3",
            warnings=warnings,
        )
        outreach, error = _load_json(paths["outreach_results"])
        if error:
            issues.append(f"outreach_results.json parse failed: {error[:180]}")
        elif not isinstance(outreach, dict):
            issues.append("outreach_results.json is not a dict document")
        else:
            if "data_quality" not in outreach:
                issues.append("outreach_results.json missing data_quality")
            quality = outreach.get("data_quality") or {}
            summary["l3_data_quality"] = quality
            coverage = quality.get("analysis_coverage_ratio")
            if coverage is not None and coverage < 0.95:
                warnings.append(f"L3 analysis_coverage_ratio is below 95%: {coverage}")
            recommendations = outreach.get("recommendations", outreach.get("top_recommendations", [])) or []
            summary["l3_recommendations"] = len(recommendations)
            total_profiles = outreach.get("total_profiles")
            if isinstance(total_profiles, (int, float)):
                summary["l3_total_profiles_at_generation"] = int(total_profiles)
                if profile_count is not None and int(total_profiles) != profile_count:
                    issues.append(
                        "outreach_results.json was generated from "
                        f"{int(total_profiles)} profiles but creator_profiles.tsv has {profile_count}; rerun L3"
                    )
            elif profile_count is not None and recommendations and len(recommendations) != profile_count:
                warnings.append(
                    "outreach_results.json recommendation count "
                    f"({len(recommendations)}) does not match creator_profiles.tsv count ({profile_count}); "
                    "confirm L3 was regenerated after the latest profile refresh"
                )
            analysis_rows_loaded = quality.get("analysis_rows_loaded")
            if (
                isinstance(analysis_rows_loaded, (int, float))
                and l2_result_count is not None
                and int(analysis_rows_loaded) != l2_result_count
            ):
                warnings.append(
                    "outreach_results.json loaded "
                    f"{int(analysis_rows_loaded)} L2 rows but analysis_results.json has {l2_result_count}; rerun L3"
                )
            if not recommendations:
                issues.append("outreach_results.json has no recommendations")
            else:
                missing = sorted(REQUIRED_L3_FIELDS - set(recommendations[0].keys()))
                if missing:
                    issues.append(f"L3 first recommendation missing fields: {', '.join(missing)}")

    if paths["candidate_db"].exists():
        try:
            conn = sqlite3.connect(str(paths["candidate_db"]))
            conn.row_factory = sqlite3.Row
            rows = [dict(row) for row in conn.execute("SELECT creator_id, outreach_status FROM candidates").fetchall()]
            conn.close()
            summary["candidate_db_rows"] = len(rows)
            recommendation_ids = {row.get("creator_id") for row in recommendations}
            stale_unworked = [
                row["creator_id"]
                for row in rows
                if row.get("outreach_status") == "candidate" and recommendation_ids and row.get("creator_id") not in recommendation_ids
            ]
            summary["stale_unworked_candidates"] = stale_unworked
            if stale_unworked:
                issues.append(f"candidate DB has stale unworked candidates: {', '.join(stale_unworked[:5])}")
        except Exception as exc:
            issues.append(f"candidate DB check failed: {str(exc)[:180]}")

    summary["ok"] = not issues
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Lumos influencer pipeline artifact health")
    parser.add_argument(
        "--data-root",
        default=str(_PROJECT_ROOT / "data"),
        help="Data root directory to check",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    args = parser.parse_args(argv)

    summary = run_health_check(Path(args.data_root))
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        status = "OK" if summary["ok"] else "FAILED"
        print(f"[Health] {status}: {args.data_root}")
        for issue in summary["issues"]:
            print(f"[Health][issue] {issue}")
        for warning in summary["warnings"]:
            print(f"[Health][warning] {warning}")
        for platform, coverage in summary.get("platform_evidence_coverage", {}).items():
            print(
                f"[Health][coverage] {platform}: "
                f"{coverage['covered_creator_count']}/{coverage['creator_count']} creators covered, "
                f"gap={coverage['creators_without_content_evidence']}, "
                f"recent_90d={coverage['recent_90_day_evidence_count']}"
            )
        for action in summary.get("recommended_actions", []):
            print(f"[Health][action] {action}")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Build content metrics and quality summaries from local KOL_PR assets."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlsplit, urlunsplit

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric
from influencer_marketing_system.shared.utils import (
    classify_content_type,
    normalize_url,
    read_jsonl,
    read_tsv,
    write_json,
    write_jsonl,
)

DEFAULT_KOL_PR_DIR = _PROJECT_ROOT.parent / "KOL_PR"


def parse_num(value: str) -> Optional[int]:
    """Parse local KOL numeric strings such as 1.2K, 5617 views, or 1412次观看."""
    if not value or str(value).strip() in {"Unknown", "nan", "-"}:
        return None
    text = (
        str(value)
        .strip()
        .replace(",", "")
        .replace("次观看", "")
        .replace("views", "")
        .replace("view", "")
        .strip()
    )
    match = re.search(r"([\d.]+)\s*([KkMm万千]?)", text)
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit in {"k", "千"}:
        number *= 1_000
    elif unit == "m":
        number *= 1_000_000
    elif unit == "万":
        number *= 10_000
    return int(number)


def parse_er(value: str) -> Optional[float]:
    if value is None:
        return None
    text = str(value).replace("%", "").strip()
    if not text or text in {"Unknown", "nan", "-"}:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_published_at(value: str, now: Optional[datetime] = None) -> str:
    """Normalize local absolute or relative publish dates to ISO yyyy-mm-dd."""
    if value is None:
        return ""
    text = str(value).strip()
    if not text or text in {"Unknown", "nan", "-"}:
        return ""

    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        pass

    base = now or datetime.now()
    match = re.search(
        r"(\d+(?:\.\d+)?)\s*(秒|分钟|小時|小时|天|日|周|週|星期|个月|月|年|second|minute|hour|day|week|month|year)s?\s*(?:前|ago)?",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return text

    amount = float(match.group(1))
    unit = match.group(2).lower()
    if unit in {"秒", "second"}:
        delta = timedelta(seconds=amount)
    elif unit in {"分钟", "minute"}:
        delta = timedelta(minutes=amount)
    elif unit in {"小時", "小时", "hour"}:
        delta = timedelta(hours=amount)
    elif unit in {"天", "日", "day"}:
        delta = timedelta(days=amount)
    elif unit in {"周", "週", "星期", "week"}:
        delta = timedelta(days=amount * 7)
    elif unit in {"个月", "月", "month"}:
        delta = timedelta(days=amount * 30)
    elif unit in {"年", "year"}:
        delta = timedelta(days=amount * 365)
    else:
        return text
    return (base - delta).date().isoformat()


def normalize_content_url(value: str) -> str:
    """Return a stable content URL suitable for cross-source deduplication.

    ``normalize_url`` deliberately retains YouTube's ``v`` parameter.  Preserve
    that behavior here: a watch URL without ``v`` identifies a page, not a video.
    """
    url = normalize_url(str(value or ""))
    if not url:
        return ""
    parsed = urlsplit(url)
    if not parsed.scheme or not parsed.netloc:
        return url
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path.rstrip("/") if parsed.path != "/" else parsed.path,
            parsed.query,
            "",
        )
    )


def content_evidence_key(row: Dict[str, Any]) -> str:
    """Use normalized URL first, then content_id, for idempotent evidence imports."""
    url = normalize_content_url(str(row.get("url") or ""))
    if url:
        return f"url:{url}"
    content_id = str(row.get("content_id") or "").strip()
    return f"id:{content_id}" if content_id else ""


def _parse_evidence_date(value: Any) -> Optional[date]:
    normalized = parse_published_at(str(value or ""))
    try:
        return date.fromisoformat(normalized)
    except ValueError:
        return None


def _missing_value(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _metric_platform(row: Dict[str, Any]) -> str:
    return (
        _normalize_platform(row.get("platform", ""))
        or _platform_from_url(str(row.get("url") or ""))
        or _platform_from_creator_id(str(row.get("creator_id") or ""))
        or "unknown"
    )


def normalize_content_metric_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Apply the portable ContentMetric evidence contract to one JSON row.

    The shared dataclass names the creator field ``creator_id``.  Every source
    therefore emits that canonical creator identifier together with platform,
    URL, title, publishing/engagement fields, confidence, source file and flags.
    """
    normalized = dict(row)
    normalized["creator_id"] = str(normalized.get("creator_id") or "").strip()
    normalized["url"] = normalize_content_url(str(normalized.get("url") or ""))
    normalized["platform"] = _metric_platform(normalized)
    normalized["title"] = str(normalized.get("title") or "").strip()
    normalized["published_at"] = parse_published_at(str(normalized.get("published_at") or ""))
    normalized["source_file"] = str(normalized.get("source_file") or "").strip()
    normalized["content_id"] = str(normalized.get("content_id") or "").strip()
    if not normalized["content_id"]:
        identity = normalized["url"] or "|".join(
            (
                normalized["creator_id"],
                normalized["platform"],
                normalized["title"],
                normalized["published_at"],
                normalized["source_file"],
            )
        )
        normalized["content_id"] = f"cm_{hashlib.sha1(identity.encode('utf-8')).hexdigest()[:16]}"
    try:
        normalized["confidence"] = float(normalized.get("confidence") or 0.0)
    except (TypeError, ValueError):
        normalized["confidence"] = 0.0

    existing_flags = normalized.get("data_quality_flags") or []
    if isinstance(existing_flags, str):
        existing_flags = [flag.strip() for flag in existing_flags.split("|") if flag.strip()]
    flags = {str(flag) for flag in existing_flags if str(flag).strip()}
    required_flags = {
        "missing_creator": not normalized["creator_id"],
        "missing_platform": normalized["platform"] == "unknown",
        "missing_title": not normalized["title"],
        "missing_published_at": not _parse_evidence_date(normalized["published_at"]),
        "missing_views": _missing_value(normalized.get("views")),
        "missing_likes": _missing_value(normalized.get("likes")),
        "missing_url": not normalized["url"],
        "missing_source_file": not normalized["source_file"],
        "low_confidence": normalized["confidence"] < 0.7,
    }
    for flag, required in required_flags.items():
        if required:
            flags.add(flag)
        else:
            flags.discard(flag)
    normalized["data_quality_flags"] = sorted(flags)
    return normalized


def merge_content_metrics(data_root: Path, metrics: Iterable[ContentMetric | Dict[str, Any]]) -> Dict[str, Any]:
    """Merge evidence into the canonical JSONL store without duplicate appends."""
    path = Path(data_root) / "raw" / "content_metrics.jsonl"
    existing_rows = [normalize_content_metric_row(row) for row in read_jsonl(path)]
    rows: List[Dict[str, Any]] = []
    seen: set[str] = set()
    existing_duplicate_count = 0
    for row in existing_rows:
        key = content_evidence_key(row)
        if key and key in seen:
            existing_duplicate_count += 1
            continue
        if key:
            seen.add(key)
        rows.append(row)

    appended_count = 0
    skipped_duplicate_count = 0
    candidates = list(metrics)
    for metric in candidates:
        raw_row = metric.to_dict() if isinstance(metric, ContentMetric) else dict(metric)
        row = normalize_content_metric_row(raw_row)
        key = content_evidence_key(row)
        if key and key in seen:
            skipped_duplicate_count += 1
            continue
        if key:
            seen.add(key)
        rows.append(row)
        appended_count += 1

    write_jsonl(path, rows)
    return {
        "content_metrics_path": str(path),
        "existing_count": len(existing_rows),
        "candidate_count": len(candidates),
        "appended_count": appended_count,
        "skipped_duplicate_count": skipped_duplicate_count,
        "existing_duplicate_count": existing_duplicate_count,
        "total_count": len(rows),
    }


def build_data_quality_summary(
    data_root: Path,
    *,
    source_dir: Path | None = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Summarize ContentMetric coverage and field quality, including 90-day recency."""
    data_root = Path(data_root)
    now_dt = now or datetime.now()
    cutoff = now_dt.date() - timedelta(days=90)
    metrics = [normalize_content_metric_row(row) for row in read_jsonl(data_root / "raw" / "content_metrics.jsonl")]
    profile_id_platform: Dict[str, str] = {}
    profile_counts: Dict[str, int] = {}
    profiles_path = data_root / "processed" / "creator_profiles.tsv"
    if profiles_path.exists():
        for profile in read_tsv(profiles_path):
            creator_id = str(profile.get("creator_id") or "").strip().lower()
            platform = _normalize_platform(profile.get("platform", "")) or _platform_from_creator_id(creator_id) or "unknown"
            profile_counts[platform] = profile_counts.get(platform, 0) + 1
            if creator_id:
                profile_id_platform[creator_id] = platform

    metric_platforms = {_metric_platform(metric) for metric in metrics}
    platforms = sorted(set(profile_counts) | metric_platforms)
    platform_summary: Dict[str, Dict[str, Any]] = {}
    for platform in platforms:
        platform_metrics = [metric for metric in metrics if _metric_platform(metric) == platform]
        evidence_creator_ids = {str(metric.get("creator_id") or "").strip().lower() for metric in platform_metrics if metric.get("creator_id")}
        creator_count = profile_counts.get(platform, len(evidence_creator_ids))
        covered_profile_ids = (
            evidence_creator_ids & {creator_id for creator_id, creator_platform in profile_id_platform.items() if creator_platform == platform}
            if platform in profile_counts
            else evidence_creator_ids
        )
        covered_creator_count = len(covered_profile_ids)
        platform_summary[platform] = {
            "creator_count": creator_count,
            "evidence_creator_count": len(evidence_creator_ids),
            "covered_creator_count": covered_creator_count,
            "creators_without_evidence": max(creator_count - covered_creator_count, 0),
            "evidence_coverage_ratio": round(covered_creator_count / creator_count, 4) if creator_count else None,
            "content_metric_count": len(platform_metrics),
            "recent_90_day_evidence_count": sum(
                1
                for metric in platform_metrics
                if (published := _parse_evidence_date(metric.get("published_at"))) is not None and published >= cutoff
            ),
            "missing_published_at_count": sum(1 for metric in platform_metrics if _parse_evidence_date(metric.get("published_at")) is None),
            "missing_views_count": sum(1 for metric in platform_metrics if _missing_value(metric.get("views"))),
            "missing_likes_count": sum(1 for metric in platform_metrics if _missing_value(metric.get("likes"))),
            "low_confidence_count": sum(1 for metric in platform_metrics if float(metric.get("confidence") or 0) < 0.7),
        }

    total = len(metrics)
    covered_creator_ids = {str(metric.get("creator_id") or "").strip().lower() for metric in metrics if metric.get("creator_id")}
    summary = {
        "generated_at": now_dt.isoformat(),
        "source_dir": str(source_dir) if source_dir else "",
        "content_metric_count": total,
        "covered_creator_count": len(covered_creator_ids),
        "missing_published_at_count": sum(1 for metric in metrics if _parse_evidence_date(metric.get("published_at")) is None),
        "missing_published_at_pct": round(sum(1 for metric in metrics if _parse_evidence_date(metric.get("published_at")) is None) / max(total, 1) * 100, 2),
        "missing_views_count": sum(1 for metric in metrics if _missing_value(metric.get("views"))),
        "missing_views_pct": round(sum(1 for metric in metrics if _missing_value(metric.get("views"))) / max(total, 1) * 100, 2),
        "missing_likes_count": sum(1 for metric in metrics if _missing_value(metric.get("likes"))),
        "low_confidence_count": sum(1 for metric in metrics if float(metric.get("confidence") or 0) < 0.7),
        "quality_flags": sorted({flag for metric in metrics for flag in metric.get("data_quality_flags", [])}),
        "recent_90_day_evidence_count": sum(
            1
            for metric in metrics
            if (published := _parse_evidence_date(metric.get("published_at"))) is not None and published >= cutoff
        ),
        "platforms": platform_summary,
    }
    write_json(data_root / "raw" / "data_quality_summary.json", summary)
    return summary


def _split_pipe(value: str) -> List[str]:
    if not value or str(value).strip() == "Unknown":
        return []
    return [part.strip() for part in str(value).split("|") if part.strip() and part.strip() != "Unknown"]


ProfileIdMap = Dict[str, Dict[str, str]]


def _normalize_name(value: str) -> str:
    return str(value or "").strip().lower()


def _normalize_platform(value: str) -> str:
    text = str(value or "").strip().lower()
    if not text or text in {"unknown", "nan", "-"}:
        return ""
    if "youtube" in text or re.search(r"\byt\b", text):
        return "youtube"
    if "instagram" in text or re.search(r"\big\b", text):
        return "instagram"
    if "tiktok" in text or "tik tok" in text:
        return "tiktok"
    if "reddit" in text:
        return "reddit"
    if "website" in text or "blog" in text:
        return "website"
    return text


def _platform_from_url(url: str) -> str:
    text = str(url or "").strip().lower()
    if "youtube.com" in text or "youtu.be" in text:
        return "youtube"
    if "instagram.com" in text:
        return "instagram"
    if "tiktok.com" in text:
        return "tiktok"
    if "reddit.com" in text:
        return "reddit"
    return ""


def _platform_from_creator_id(creator_id: str) -> str:
    text = str(creator_id or "").strip().lower()
    if text.startswith(("youtube_", "yt_")):
        return "youtube"
    if text.startswith(("instagram_", "ig_")):
        return "instagram"
    if text.startswith(("tiktok_", "tt_")):
        return "tiktok"
    if text.startswith("reddit_"):
        return "reddit"
    return ""


def _source_platform(row: Dict[str, Any], urls: Optional[List[str]] = None) -> str:
    for url in urls or []:
        platform = _platform_from_url(url)
        if platform:
            return platform
    for field in ("平台", "Platform", "platform", "source_platform"):
        platform = _normalize_platform(row.get(field, ""))
        if platform:
            return platform
    return "youtube"


def _safe_creator_id(name: str, platform: str = "youtube") -> str:
    prefix = _normalize_platform(platform) or "creator"
    key = re.sub(r"[^A-Za-z0-9]+", "_", name.strip().lower()).strip("_")
    return f"{prefix}_{key[:80] or 'unknown'}"


def _load_profile_id_map(data_root: Path) -> ProfileIdMap:
    profiles_path = data_root / "processed" / "creator_profiles.tsv"
    if not profiles_path.exists():
        return {}
    rows = read_tsv(profiles_path)
    by_platform: ProfileIdMap = {}
    for row in rows:
        name = _normalize_name(row.get("name", ""))
        creator_id = str(row.get("creator_id", "")).strip()
        if not name or not creator_id:
            continue
        platform = _normalize_platform(row.get("platform", "")) or _platform_from_creator_id(creator_id)
        if not platform:
            continue
        by_platform.setdefault(platform, {}).setdefault(name, creator_id)
    return by_platform


def _find_creator_id(name: str, profile_id_map: ProfileIdMap, preferred_platform: str = "youtube") -> str:
    platform = _normalize_platform(preferred_platform) or "youtube"
    platform_profiles = profile_id_map.get(platform, {})
    key = _normalize_name(name)
    if key in platform_profiles:
        return platform_profiles[key]
    normalized = re.sub(r"[^a-z0-9]+", "", key)
    for profile_name, creator_id in platform_profiles.items():
        profile_norm = re.sub(r"[^a-z0-9]+", "", profile_name)
        if normalized and profile_norm and (normalized in profile_norm or profile_norm in normalized):
            return creator_id
    return _safe_creator_id(name, platform)


def _load_engagement_map(kol_pr_dir: Path) -> Dict[str, Dict[str, Any]]:
    engagement: Dict[str, Dict[str, Any]] = {}

    master_path = kol_pr_dir / "lumos_kol_koc_master_v2_2026-05-12.tsv"
    if master_path.exists():
        with master_path.open("r", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                name = row.get("Creator", "").strip()
                if not name:
                    continue
                avg_views = parse_num(row.get("AvgViews", ""))
                avg_er = parse_er(row.get("AvgEng", ""))
                engagement[name.lower()] = {
                    "avg_views": avg_views,
                    "avg_er": avg_er,
                    "avg_likes": int(avg_views * avg_er / 100) if avg_views and avg_er else None,
                }

    engagement_path = kol_pr_dir / "lumos_engagement_data_2026-05-12.json"
    if engagement_path.exists():
        data = json.loads(engagement_path.read_text(encoding="utf-8"))
        for name, row in data.items():
            key = name.lower().strip()
            engagement.setdefault(key, {})
            engagement[key].update({
                "avg_views": parse_num(row.get("avg_views", "")),
                "avg_er": parse_er(row.get("avg_eng", "")),
                "avg_likes": parse_num(row.get("avg_likes", "")),
            })

    return engagement


def _load_integrated_rows(kol_pr_dir: Path) -> List[Dict[str, Any]]:
    json_path = kol_pr_dir / "lumos_kol_koc_integrated_metrics_2026-05-12.json"
    if json_path.exists():
        return json.loads(json_path.read_text(encoding="utf-8"))

    tsv_path = kol_pr_dir / "lumos_kol_koc_integrated_metrics_2026-05-12.tsv"
    if tsv_path.exists():
        return read_tsv(tsv_path)
    return []


def _integrated_source_path(kol_pr_dir: Path) -> Path:
    json_path = kol_pr_dir / "lumos_kol_koc_integrated_metrics_2026-05-12.json"
    if json_path.exists():
        return json_path
    return kol_pr_dir / "lumos_kol_koc_integrated_metrics_2026-05-12.tsv"


def _historical_content_id(
    creator_id: str,
    title: str,
    url: str,
    published_at: str,
    source_file: str,
) -> str:
    identity = normalize_content_url(url) or "|".join((creator_id, title, published_at, source_file))
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:16]
    return f"cm_{creator_id}_{digest}"


def _quality_flags(row: Dict[str, Any]) -> List[str]:
    flags = []
    if not row.get("published_at"):
        flags.append("missing_published_at")
    if row.get("views") is None:
        flags.append("missing_views")
    if row.get("likes") is None:
        flags.append("missing_likes")
    if row.get("url") == "":
        flags.append("missing_url")
    if row.get("confidence", 0) < 0.7:
        flags.append("low_confidence")
    return flags


def build_content_metrics(
    data_root: Path,
    kol_pr_dir: Path = DEFAULT_KOL_PR_DIR,
) -> Dict[str, Any]:
    """Build content_metrics.jsonl plus data_quality_summary.json.

    Returns the data quality summary for callers that need to surface it.
    """
    data_root = Path(data_root)
    kol_pr_dir = Path(kol_pr_dir)
    profile_id_map = _load_profile_id_map(data_root)
    engagement = _load_engagement_map(kol_pr_dir)
    rows = _load_integrated_rows(kol_pr_dir)

    metrics: List[ContentMetric] = []
    now_dt = datetime.now()
    now = now_dt.isoformat()
    source_file = str(_integrated_source_path(kol_pr_dir))

    for row in rows:
        name = str(row.get("创作者名称", "")).strip()
        if not name:
            continue
        titles = _split_pipe(row.get("最近5条内容标题", ""))
        urls = _split_pipe(row.get("最近5条内容URL", ""))
        views = [parse_num(v) for v in _split_pipe(row.get("最近5条播放量", ""))]
        published = _split_pipe(row.get("最近5条发布时间", ""))
        types = _split_pipe(row.get("视频/内容类型", ""))
        if not titles:
            continue

        source_platform = _source_platform(row, urls)
        creator_id = _find_creator_id(name, profile_id_map, preferred_platform=source_platform)
        avg_er = engagement.get(name.lower(), {}).get("avg_er")

        for index, title in enumerate(titles[:5]):
            view_count = views[index] if index < len(views) else None
            engagement_rate = avg_er if avg_er is not None else None
            likes = int(view_count * engagement_rate / 100) if view_count and engagement_rate else None
            metric_row = {
                "content_id": _historical_content_id(
                    creator_id,
                    title,
                    urls[index] if index < len(urls) else "",
                    parse_published_at(published[index], now=now_dt) if index < len(published) else "",
                    source_file,
                ),
                "creator_id": creator_id,
                "title": title,
                "url": urls[index] if index < len(urls) else "",
                "platform": source_platform,
                "content_type": types[index] if index < len(types) else classify_content_type(title),
                "published_at": parse_published_at(published[index], now=now_dt) if index < len(published) else "",
                "views": view_count,
                "likes": likes,
                "comments": None,
                "shares": None,
                "engagement_rate": round(engagement_rate, 2) if engagement_rate is not None else None,
                "video_duration_sec": None,
                "hashtags": [],
                "mentioned_brands": [],
                "collected_at": now,
                "confidence": 0.75 if view_count else 0.60,
                "source_file": source_file,
            }
            metric_row["data_quality_flags"] = _quality_flags(metric_row)
            metrics.append(ContentMetric(**metric_row))

    merge_summary = merge_content_metrics(data_root, metrics)
    summary = build_data_quality_summary(data_root, source_dir=kol_pr_dir, now=now_dt)
    summary["historical_import"] = merge_summary
    write_json(data_root / "raw" / "data_quality_summary.json", summary)
    return summary


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build content metrics from local KOL_PR data")
    parser.add_argument("--data-root", type=Path, default=_PROJECT_ROOT / "data")
    parser.add_argument("--kol-pr-dir", type=Path, default=DEFAULT_KOL_PR_DIR)
    args = parser.parse_args(list(argv) if argv is not None else None)

    summary = build_content_metrics(data_root=args.data_root, kol_pr_dir=args.kol_pr_dir)
    print(
        "Built content metrics: "
        f"{summary['content_metric_count']} rows, "
        f"{summary['covered_creator_count']} creators, "
        f"{summary['missing_published_at_pct']}% missing published_at"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

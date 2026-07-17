#!/usr/bin/env python3
"""Import saved last30days JSON evidence into Lumos content metrics."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (_REPO_ROOT, _PROJECT_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from influencer_marketing_system.shared.models import ContentMetric
from influencer_marketing_system.shared.utils import classify_content_type, write_json
from influencer_marketing_system.scripts.import_content_metrics import (
    build_data_quality_summary,
    content_evidence_key,
    merge_content_metrics,
    normalize_content_url,
    parse_published_at,
)

LAST30DAYS_SCRIPT = Path(
    os.environ.get(
        "LAST30DAYS_SCRIPT",
        Path.home() / ".agents" / "skills" / "last30days" / "scripts" / "last30days.py",
    )
).expanduser()
LAST30DAYS_PYTHON = PREFERRED_PYTHON = Path(
    os.environ.get("LAST30DAYS_PYTHON", shutil.which("python3.12") or sys.executable)
).expanduser()


def _is_python_312_or_newer(executable: str | Path) -> bool:
    try:
        result = subprocess.run(
            [str(executable), "-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def find_last30days_python() -> Optional[Path]:
    """Locate a Python 3.12+ interpreter usable by the last30days engine."""
    candidates: list[str | Path] = []
    env_python = os.environ.get("LAST30DAYS_PYTHON")
    if env_python:
        candidates.append(env_python)
    candidates.append(PREFERRED_PYTHON)
    path_python = shutil.which("python3.12")
    if path_python:
        candidates.append(path_python)

    seen: set[str] = set()
    for candidate in candidates:
        candidate_path = Path(candidate).expanduser()
        key = str(candidate_path)
        if key in seen:
            continue
        seen.add(key)
        if candidate_path.exists() and _is_python_312_or_newer(candidate_path):
            return candidate_path
    return None


def run_last30days_diagnose(
    python_executable: str | Path | None = None,
    script_path: Path = LAST30DAYS_SCRIPT,
    timeout: int = 60,
) -> dict[str, Any]:
    """Run last30days --diagnose and return JSON, or an unavailable payload."""
    py = Path(python_executable) if python_executable else find_last30days_python()
    if py is None:
        return {"status": "unavailable", "reason": "python_3_12_not_found"}
    if not script_path.exists():
        return {"status": "unavailable", "reason": "last30days_script_not_found", "script": str(script_path)}

    try:
        result = subprocess.run(
            [str(py), str(script_path), "--diagnose", "--emit=json"],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"status": "unavailable", "reason": "diagnose_runtime_error", "error": str(exc)}

    if result.returncode != 0:
        return {
            "status": "unavailable",
            "reason": "diagnose_failed",
            "returncode": result.returncode,
            "stderr": result.stderr.strip()[:2000],
        }
    stdout = result.stdout.strip()
    json_text = stdout
    if stdout and not stdout.startswith("{"):
        start = stdout.find("{")
        end = stdout.rfind("}")
        if start >= 0 and end > start:
            json_text = stdout[start : end + 1]
    try:
        payload = json.loads(json_text)
    except json.JSONDecodeError as exc:
        return {
            "status": "unavailable",
            "reason": "diagnose_json_parse_error",
            "error": str(exc),
            "stdout": result.stdout.strip()[:2000],
        }
    if isinstance(payload, dict):
        payload.setdefault("status", "available")
        return payload
    return {"status": "unavailable", "reason": "diagnose_json_not_object"}


def diagnose_last30days_runtime(
    python_bin: str | Path | None = None,
    python_path: str | Path | None = None,
    script_path: Path = LAST30DAYS_SCRIPT,
    last30days_script: Path | None = None,
) -> dict[str, Any]:
    """Compatibility wrapper for checking last30days runtime availability."""
    py = python_bin or python_path
    script = last30days_script or script_path
    return run_last30days_diagnose(python_executable=py, script_path=Path(script))


diagnose_last30days = diagnose = diagnose_last30days_runtime


def _num(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def _first_number(data: dict[str, Any], keys: Iterable[str]) -> Optional[int]:
    for key in keys:
        value = _num(data.get(key))
        if value is not None:
            return value
    return None


def _platform_from_url(url: str) -> str:
    host = urlparse(url or "").netloc.lower()
    if "youtube.com" in host or "youtu.be" in host:
        return "youtube"
    if "instagram.com" in host:
        return "instagram"
    if "tiktok.com" in host:
        return "tiktok"
    if "reddit.com" in host:
        return "reddit"
    if "x.com" in host or "twitter.com" in host:
        return "x"
    if "github.com" in host:
        return "github"
    return ""


def _safe_id(prefix: str, *parts: str) -> str:
    raw = "_".join(part for part in parts if part)
    cleaned = "".join(ch.lower() if ch.isalnum() else "_" for ch in raw).strip("_")
    cleaned = "_".join(part for part in cleaned.split("_") if part)
    return f"{prefix}_{cleaned[:80] or 'unknown'}"


def _content_id(item: dict[str, Any], source: str) -> str:
    url = normalize_content_url(str(item.get("url") or ""))
    if item.get("item_id"):
        return _safe_id("l30d", source, str(item["item_id"]))
    if item.get("source_item_id"):
        return _safe_id("l30d", source, str(item["source_item_id"]))
    basis = url or json.dumps(item, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha1(basis.encode("utf-8")).hexdigest()[:16]
    return f"l30d_{source}_{digest}"


def _query_label(item: dict[str, Any]) -> str:
    metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    for key in ("query", "subquery", "subquery_label", "label", "search_query", "ranking_query"):
        value = metadata.get(key) or item.get(key)
        if value:
            return str(value)
    return ""


def _confidence(item: dict[str, Any]) -> float:
    date_confidence = str(item.get("date_confidence") or "").lower()
    if date_confidence == "high":
        return 0.82
    if date_confidence in {"med", "medium"}:
        return 0.70
    return 0.58


def _quality_flags(
    item: dict[str, Any],
    *,
    source_file: Path,
    topic: str,
    source: str,
    platform: str,
    used_score_as_likes: bool,
) -> list[str]:
    flags: list[str] = [
        f"source_file={source_file}",
        f"last30days_source={source}",
        f"source_platform={platform or source or 'unknown'}",
        f"date_confidence={item.get('date_confidence') or 'low'}",
    ]
    if topic:
        flags.append(f"last30days_topic={topic}")
    query = _query_label(item)
    if query:
        flags.append(f"last30days_query={query}")
    if not item.get("published_at"):
        flags.append("missing_published_at")
    if not item.get("url"):
        flags.append("missing_url")
    engagement = item.get("engagement") if isinstance(item.get("engagement"), dict) else {}
    if _first_number(engagement, ("views", "view_count", "viewCount", "plays", "play_count")) is None:
        flags.append("missing_views")
    if (
        _first_number(engagement, ("likes", "like_count", "likeCount")) is None
        and _first_number(engagement, ("upvotes", "upvote_count", "score")) is None
    ):
        flags.append("missing_likes")
    if used_score_as_likes:
        flags.append("score_or_upvotes_mapped_to_likes")
    if _confidence(item) < 0.7:
        flags.append("low_confidence")
    return flags


def _metric_from_item(
    item: dict[str, Any],
    source: str,
    source_file: Path,
    topic: str,
    collected_at: str,
    *,
    preserve_flags: bool = True,
) -> ContentMetric:
    engagement = item.get("engagement") if isinstance(item.get("engagement"), dict) else {}
    if not engagement:
        engagement = {
            key: item.get(key)
            for key in ("views", "likes", "comments", "shares", "score", "upvotes", "num_comments")
            if key in item
        }
    url = normalize_content_url(str(item.get("url") or ""))
    platform = str(item.get("platform") or "").lower() or _platform_from_url(url) or str(item.get("source") or source or "").lower()
    views = _first_number(engagement, ("views", "view_count", "viewCount", "plays", "play_count"))
    likes = _first_number(engagement, ("likes", "like_count", "likeCount"))
    used_score_as_likes = False
    if likes is None:
        likes = _first_number(engagement, ("upvotes", "upvote_count", "score"))
        used_score_as_likes = likes is not None
    comments = _first_number(engagement, ("comments", "comment_count", "num_comments", "replies", "reply_count"))
    engagement_rate = None
    if item.get("engagement_rate") is not None:
        try:
            engagement_rate = round(float(item["engagement_rate"]), 2)
        except (TypeError, ValueError):
            engagement_rate = None
    elif views and likes is not None:
        engagement_rate = round(likes / views * 100, 2)
    author = str(item.get("author") or item.get("container") or platform or source or "unknown")
    creator_id = str(item.get("creator_id") or "").strip() or _safe_id(platform or "last30days", author)
    flags = _quality_flags(
        {**item, "engagement": engagement},
        source_file=source_file,
        topic=topic,
        source=source,
        platform=platform,
        used_score_as_likes=used_score_as_likes,
    )
    if not preserve_flags:
        flags = [
            flag
            for flag in flags
            if flag in {"missing_published_at", "missing_url", "missing_views", "missing_likes"}
        ]

    return ContentMetric(
        content_id=_content_id(item, source),
        creator_id=creator_id,
        title=str(item.get("title") or item.get("snippet") or "").strip(),
        url=url,
        platform=platform,
        content_type=str(item.get("content_type") or "") or classify_content_type(str(item.get("title") or item.get("snippet") or "")),
        published_at=parse_published_at(str(item.get("published_at") or "")),
        views=views,
        likes=likes,
        comments=comments,
        shares=_first_number(engagement, ("shares", "share_count", "reposts", "retweets")),
        engagement_rate=engagement_rate,
        video_duration_sec=None,
        hashtags=[],
        mentioned_brands=[],
        collected_at=collected_at,
        confidence=_confidence(item),
        source_file=str(source_file),
        data_quality_flags=flags,
    )


def parse_last30days_json(input_json: Path, topic: str | None = None, limit: int | None = None) -> list[ContentMetric]:
    """Parse last30days JSON into Lumos ContentMetric rows."""
    payload = json.loads(Path(input_json).read_text(encoding="utf-8"))
    report_topic = str(topic or payload.get("topic") or "").strip()
    items_by_source = payload.get("items_by_source")
    preserve_flags = True
    if items_by_source is None and isinstance(payload.get("items"), list):
        items_by_source = {}
        preserve_flags = False
        for item in payload["items"]:
            if isinstance(item, dict):
                source = str(item.get("source") or item.get("platform") or "unknown")
                items_by_source.setdefault(source, []).append(item)
    if items_by_source is None:
        items_by_source = {}
    if not isinstance(items_by_source, dict):
        raise ValueError("last30days JSON must contain an object-shaped items_by_source")

    collected_at = datetime.now().isoformat()
    metrics: list[ContentMetric] = []
    for source, items in items_by_source.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            metrics.append(
                _metric_from_item(
                    item,
                    str(source),
                    Path(input_json),
                    report_topic,
                    collected_at,
                    preserve_flags=preserve_flags,
                )
            )
            if limit is not None and len(metrics) >= limit:
                return metrics
    return metrics


def parse_source_items(source_path: Path, topic: str | None = None, limit: int | None = None) -> list[ContentMetric]:
    """Compatibility wrapper for saved last30days JSON source items."""
    return parse_last30days_json(source_path, topic=topic, limit=limit)


load_source_items = parse_source_items
parse_last30days_source_items = parse_source_items


def _dedupe_key(row: dict[str, Any]) -> str:
    return content_evidence_key(row)


def append_content_metrics(data_root: Path, metrics: list[ContentMetric]) -> dict[str, Any]:
    """Append imported rows to content_metrics.jsonl while skipping URL/content_id duplicates."""
    return merge_content_metrics(data_root, metrics)


def import_last30days_evidence(
    source_path: Path,
    data_root: Path,
    topic: str | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Import saved last30days JSON and update content metrics plus summary."""
    metrics = parse_last30days_json(source_path, topic=topic, limit=limit)
    append_summary = append_content_metrics(data_root, metrics)
    return write_evidence_summary(data_root, source_path, metrics, append_summary)


import_evidence = import_last30days_evidence
build_content_metrics_from_last30days = import_last30days_evidence


def write_evidence_summary(data_root: Path, input_json: Path, metrics: list[ContentMetric], append_summary: dict[str, Any]) -> dict[str, Any]:
    by_platform: dict[str, int] = {}
    for metric in metrics:
        by_platform[metric.platform or "unknown"] = by_platform.get(metric.platform or "unknown", 0) + 1
    topic_values = sorted(
        {
            flag.split("=", 1)[1]
            for metric in metrics
            for flag in metric.data_quality_flags
            if flag.startswith("last30days_topic=") and flag.split("=", 1)[1]
        }
    )
    data_quality = build_data_quality_summary(data_root)
    summary = {
        "generated_at": datetime.now().isoformat(),
        "last_imported_at": datetime.now().isoformat(),
        "source_file": str(input_json),
        "topic_count": len(topic_values),
        "topics": topic_values,
        "item_count": len(metrics),
        "candidate_count": len(metrics),
        "by_platform": dict(sorted(by_platform.items())),
        "data_quality_summary_path": str(Path(data_root) / "raw" / "data_quality_summary.json"),
        "platform_quality": data_quality.get("platforms", {}),
        **append_summary,
    }
    write_json(Path(data_root) / "raw" / "last30days_evidence_summary.json", summary)
    return summary


def run_last30days(
    topic: str,
    data_root: Path,
    *,
    mock: bool = False,
    search: str = "",
    limit: int | None = None,
    python_executable: str | Path | None = None,
    script_path: Path = LAST30DAYS_SCRIPT,
    timeout: int = 600,
) -> Path:
    """Run last30days and save clean JSON under data/raw/last30days/."""
    py = Path(python_executable) if python_executable else find_last30days_python()
    if py is None:
        raise RuntimeError("last30days requires Python 3.12+; set LAST30DAYS_PYTHON or install python3.12")
    if not script_path.exists():
        raise RuntimeError(f"last30days script not found: {script_path}")
    output_dir = Path(data_root) / "raw" / "last30days"
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(ch.lower() if ch.isalnum() else "-" for ch in topic).strip("-") or "last30days"
    output_path = output_dir / f"{slug}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    cmd = [str(py), str(script_path), topic, "--emit=json", "--output", str(output_path)]
    if mock:
        cmd.append("--mock")
    if search:
        cmd.extend(["--search", search])
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip() or f"last30days failed with {result.returncode}")
    if not output_path.exists():
        raise RuntimeError(f"last30days completed but did not write {output_path}")
    return output_path


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import last30days JSON evidence into Lumos content metrics")
    parser.add_argument("--data-root", type=Path, default=_PROJECT_ROOT / "data")
    parser.add_argument("--input-json", type=Path, help="Saved last30days --emit=json output")
    parser.add_argument("--topic", help="Topic to run or provenance override for saved JSON")
    parser.add_argument("--run", action="store_true", help="Run last30days before importing")
    parser.add_argument("--mock", action="store_true", help="Pass --mock to last30days when --run is used")
    parser.add_argument("--search", default="", help="Comma-separated last30days source list")
    parser.add_argument("--limit", type=int, help="Maximum rows to import")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.run:
        if not args.topic:
            parser.error("--run requires --topic")
        input_json = run_last30days(args.topic, args.data_root, mock=args.mock, search=args.search, limit=args.limit)
    elif args.input_json:
        input_json = args.input_json
    else:
        parser.error("provide --input-json or --run --topic")

    metrics = parse_last30days_json(input_json, topic=args.topic, limit=args.limit)
    append_summary = append_content_metrics(args.data_root, metrics)
    summary = write_evidence_summary(args.data_root, input_json, metrics, append_summary)
    print(
        "Imported last30days evidence: "
        f"{summary['appended_count']} appended, "
        f"{summary['skipped_duplicate_count']} duplicates skipped, "
        f"{summary['candidate_count']} candidates"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

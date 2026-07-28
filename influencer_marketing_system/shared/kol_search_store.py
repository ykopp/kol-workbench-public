"""Persistence helpers for historical KOL searches and discovery candidates.

The store keeps the long-lived Historical Library separate from newly
discovered candidates while using simple JSON/JSONL/TSV files that match the
rest of the influencer marketing system.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, urlunparse
from urllib.request import Request, urlopen

from .utils import read_json, read_jsonl, read_tsv, write_json, write_jsonl, write_tsv


KOL_PROVENANCE_FIELDS = ("source_pool", "source_file", "source_query")
KOL_LIST_FIELDS = ("evidence_links", *KOL_PROVENANCE_FIELDS)
KOL_REFRESH_FIELDS = {
    "target_match_status",
    "target_match_score",
    "target_evidence_coverage",
    "target_match_reasons",
    "target_unknown_fields",
    "targeting_summary",
    "seed_creator_id",
    "seed_profile_url",
    "similarity_score",
    "replacement_score",
    "replacement_basis",
    "similarity_confidence",
    "similarity_dimensions",
    "similarity_reasons",
    "similarity_unknown_fields",
    "similarity_run_id",
}
LINK_STATUSES = {"ok", "redirected", "not_found", "blocked_or_unknown", "missing"}
REVIEW_STATUSES = {"pending", "needs_evidence", "approved", "rejected"}
REVIEW_STATUS_ALIASES = {
    "needs evidence": "needs_evidence",
    "needs-review": "needs_evidence",
    "needs review": "needs_evidence",
}

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DATA_ROOT = _PROJECT_ROOT / "data"


def normalize_profile_url_for_identity(url: Any) -> str:
    """Return a stable profile URL key for dedupe."""
    if not url:
        return ""
    parsed = urlparse(str(url).strip())
    if not parsed.scheme and not parsed.netloc:
        return str(url).strip().rstrip("/").lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    path = re.sub(r"/+", "/", parsed.path).rstrip("/").lower()
    return urlunparse((parsed.scheme.lower(), netloc, path, "", "", ""))


def compact_identity(value: Any) -> str:
    """Normalize a name-like value for conservative same-platform matching."""
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def kol_identity_keys(record: Dict[str, Any]) -> List[str]:
    """Build dedupe keys from creator_id, profile_url, and platform/name."""
    keys: List[str] = []
    creator_id = str(record.get("creator_id") or "").strip().lower()
    if creator_id:
        keys.append(f"creator_id:{creator_id}")

    profile_url = normalize_profile_url_for_identity(record.get("profile_url"))
    if profile_url:
        keys.append(f"profile_url:{profile_url}")

    platform = str(record.get("platform") or "").strip().lower()
    name = compact_identity(record.get("name"))
    if platform and name:
        keys.append(f"platform_name:{platform}:{name}")

    return keys


def _as_list(value: Any) -> List[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        raw_values = value
    elif isinstance(value, tuple) or isinstance(value, set):
        raw_values = list(value)
    elif isinstance(value, str):
        stripped = value.strip()
        if stripped.startswith("["):
            try:
                parsed = json.loads(stripped)
                raw_values = parsed if isinstance(parsed, list) else [parsed]
            except json.JSONDecodeError:
                raw_values = re.split(r"\s*\|\s*", stripped)
        else:
            raw_values = re.split(r"\s*\|\s*", stripped)
    else:
        raw_values = [value]

    result: List[str] = []
    seen = set()
    for item in raw_values:
        text = str(item or "").strip()
        if text and text not in seen:
            result.append(text)
            seen.add(text)
    return result


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value in (None, ""):
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def _unique_extend(left: Any, right: Any) -> List[str]:
    merged: List[str] = []
    seen = set()
    for item in [*_as_list(left), *_as_list(right)]:
        if item not in seen:
            merged.append(item)
            seen.add(item)
    return merged


def normalize_review_lifecycle(
    record: Dict[str, Any],
    *,
    default_status: str = "",
) -> Dict[str, Any]:
    """Normalize legacy review flags into the four-state lifecycle."""
    normalized = dict(record)
    raw_status = str(normalized.get("review_status") or "").strip().lower()
    status = REVIEW_STATUS_ALIASES.get(raw_status, raw_status)
    if status not in REVIEW_STATUSES:
        status = "pending" if _as_bool(normalized.get("needs_review")) else default_status
    if status and status not in REVIEW_STATUSES:
        raise ValueError(f"Unsupported discovery review status: {status}")

    normalized["review_status"] = status
    if status:
        normalized["needs_review"] = status in {"pending", "needs_evidence"}
    else:
        normalized["needs_review"] = _as_bool(normalized.get("needs_review"))
    normalized.setdefault("review_reason", "")
    normalized.setdefault("reviewer", "")
    normalized.setdefault("reviewed_at", "")
    return normalized


def normalize_kol_record(
    record: Dict[str, Any],
    *,
    default_review_status: str = "",
) -> Dict[str, Any]:
    """Normalize list and boolean fields while preserving unknown columns."""
    normalized = dict(record)
    for field in KOL_LIST_FIELDS:
        normalized[field] = _as_list(normalized.get(field))
    normalized["needs_review"] = _as_bool(normalized.get("needs_review"))
    return normalize_review_lifecycle(normalized, default_status=default_review_status)


def attach_kol_source_metadata(
    records: Iterable[Dict[str, Any]],
    *,
    source_pool: str = "",
    source_file: str = "",
    source_query: str = "",
    evidence_links: Optional[Iterable[str]] = None,
    needs_review: Optional[bool] = None,
) -> List[Dict[str, Any]]:
    """Attach run-level source metadata to KOL records."""
    attached: List[Dict[str, Any]] = []
    for record in records:
        normalized = normalize_kol_record(record)
        if source_pool:
            normalized["source_pool"] = _unique_extend(normalized.get("source_pool"), [source_pool])
        if source_file:
            normalized["source_file"] = _unique_extend(normalized.get("source_file"), [source_file])
        if source_query:
            normalized["source_query"] = _unique_extend(normalized.get("source_query"), [source_query])
        if evidence_links:
            normalized["evidence_links"] = _unique_extend(normalized.get("evidence_links"), evidence_links)
        if needs_review is not None:
            normalized["needs_review"] = normalized.get("needs_review", False) or bool(needs_review)
        attached.append(normalized)
    return attached


def merge_kol_record(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
    """Merge one incoming record into an existing record without overwriting data."""
    merged = normalize_kol_record(existing)
    incoming = normalize_kol_record(incoming)

    for field in KOL_LIST_FIELDS:
        merged[field] = _unique_extend(merged.get(field), incoming.get(field))
    merged["needs_review"] = _as_bool(merged.get("needs_review")) or _as_bool(incoming.get("needs_review"))

    for key, value in incoming.items():
        if key in KOL_LIST_FIELDS or key == "needs_review":
            continue
        if key in KOL_REFRESH_FIELDS:
            merged[key] = value
            continue
        if _is_empty(merged.get(key)) and not _is_empty(value):
            merged[key] = value
    return normalize_review_lifecycle(merged)


def merge_dedupe_kol_records(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge and dedupe records by creator_id, profile_url, or platform/name."""
    merged: List[Optional[Dict[str, Any]]] = []
    key_to_index: Dict[str, int] = {}

    def rebuild_index() -> None:
        key_to_index.clear()
        for idx, row in enumerate(merged):
            if row is None:
                continue
            for key in kol_identity_keys(row):
                key_to_index.setdefault(key, idx)

    for record in records:
        normalized = normalize_kol_record(record)
        keys = kol_identity_keys(normalized)
        matched = sorted({key_to_index[key] for key in keys if key in key_to_index})

        if not matched:
            merged.append(normalized)
            rebuild_index()
            continue

        target_idx = matched[0]
        target = merged[target_idx] or {}
        for duplicate_idx in matched[1:]:
            duplicate = merged[duplicate_idx]
            if duplicate is not None:
                target = merge_kol_record(target, duplicate)
                merged[duplicate_idx] = None
        merged[target_idx] = merge_kol_record(target, normalized)
        rebuild_index()

    return [row for row in merged if row is not None]


def read_kol_records(path: Path) -> List[Dict[str, Any]]:
    """Read KOL records from JSON array, JSONL, or TSV."""
    if not path.exists():
        return []
    if path.suffix == ".jsonl":
        rows = read_jsonl(path)
    elif path.suffix == ".tsv":
        rows = read_tsv(path)
    else:
        data = read_json(path)
        rows = data if isinstance(data, list) else data.get("records", []) if isinstance(data, dict) else []
    return [normalize_kol_record(row) for row in rows]


def write_kol_records(path: Path, records: Iterable[Dict[str, Any]]) -> Path:
    """Write KOL records to JSON array, JSONL, or TSV."""
    rows = [normalize_kol_record(row) for row in records]
    if path.suffix == ".jsonl":
        write_jsonl(path, rows)
    elif path.suffix == ".tsv":
        fieldnames: List[str] = []
        for row in rows:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
        serializable = []
        for row in rows:
            serializable.append(
                {
                    key: json.dumps(value, ensure_ascii=False)
                    if key in KOL_LIST_FIELDS and isinstance(value, list)
                    else value
                    for key, value in row.items()
                }
            )
        write_tsv(path, serializable, fieldnames=fieldnames)
    else:
        write_json(path, rows)
    return path


class KOLSearchStore:
    """File-backed store for Historical Library and discovery candidates."""

    def __init__(
        self,
        data_root: Optional[Path] = None,
        historical_path: Optional[Path] = None,
        discovery_path: Optional[Path] = None,
    ):
        self.root = Path(data_root) if data_root else _DATA_ROOT
        self.historical_path = historical_path or self.root / "processed" / "historical_library.json"
        self.discovery_path = discovery_path or self.root / "raw" / "discovery_candidates.json"

    def load_historical_library(self) -> List[Dict[str, Any]]:
        return [
            normalize_kol_record(row, default_review_status="approved")
            for row in read_kol_records(self.historical_path)
        ]

    def save_historical_library(self, records: Iterable[Dict[str, Any]]) -> Path:
        normalized = [
            normalize_kol_record(row, default_review_status="approved") for row in records
        ]
        return write_kol_records(self.historical_path, merge_dedupe_kol_records(normalized))

    def upsert_historical_records(self, records: Iterable[Dict[str, Any]], **metadata: Any) -> List[Dict[str, Any]]:
        incoming = [
            normalize_kol_record(row, default_review_status="approved")
            for row in attach_kol_source_metadata(records, **metadata)
        ]
        merged = merge_dedupe_kol_records([*self.load_historical_library(), *incoming])
        self.save_historical_library(merged)
        return merged

    def load_discovery_candidates(self) -> List[Dict[str, Any]]:
        return [
            normalize_kol_record(row, default_review_status="pending")
            for row in read_kol_records(self.discovery_path)
        ]

    def save_discovery_candidates(self, records: Iterable[Dict[str, Any]]) -> Path:
        normalized = [
            normalize_kol_record(row, default_review_status="pending") for row in records
        ]
        return write_kol_records(self.discovery_path, merge_dedupe_kol_records(normalized))

    def upsert_discovery_candidates(self, records: Iterable[Dict[str, Any]], **metadata: Any) -> List[Dict[str, Any]]:
        incoming = [
            normalize_kol_record(row, default_review_status="pending")
            for row in attach_kol_source_metadata(records, **metadata)
        ]
        merged = merge_dedupe_kol_records([*self.load_discovery_candidates(), *incoming])
        self.save_discovery_candidates(merged)
        return merged


def _default_request(url: str, *, timeout: int = 10, allow_redirects: bool = True) -> Any:
    del allow_redirects
    request = Request(
        url,
        headers={"User-Agent": "LumosInfluencerMarketing/1.0"},
        method="GET",
    )
    return urlopen(request, timeout=timeout)


def _call_request(request_fn: Callable[..., Any], url: str, timeout: int) -> Any:
    try:
        return request_fn(url, timeout=timeout, allow_redirects=True)
    except TypeError:
        return request_fn(url)


def validate_link(
    url: Any,
    *,
    request_fn: Optional[Callable[..., Any]] = None,
    timeout: int = 10,
    now_fn: Optional[Callable[[], datetime]] = None,
) -> Dict[str, Any]:
    """Validate a link and return a testable status payload."""
    checked_at = (now_fn or (lambda: datetime.now(timezone.utc)))().isoformat()
    original_url = str(url or "").strip()
    if not original_url:
        return {
            "url": "",
            "status": "missing",
            "final_url": "",
            "http_status": None,
            "checked_at": checked_at,
        }

    request_fn = request_fn or _default_request
    try:
        response = _call_request(request_fn, original_url, timeout)
        http_status = getattr(response, "status_code", None)
        if http_status is None:
            http_status = getattr(response, "status", None)
        if http_status is None and hasattr(response, "getcode"):
            http_status = response.getcode()

        final_url = getattr(response, "url", "") or ""
        if not final_url and hasattr(response, "geturl"):
            final_url = response.geturl()
        final_url = final_url or original_url
    except HTTPError as exc:
        http_status = exc.code
        final_url = exc.geturl() or original_url
    except (URLError, TimeoutError, OSError, Exception):
        return {
            "url": original_url,
            "status": "blocked_or_unknown",
            "final_url": "",
            "http_status": None,
            "checked_at": checked_at,
        }

    if http_status in (404, 410):
        status = "not_found"
    elif http_status in (401, 403, 429) or http_status is None:
        status = "blocked_or_unknown"
    elif 300 <= int(http_status) < 400:
        status = "redirected"
    elif normalize_profile_url_for_identity(final_url) != normalize_profile_url_for_identity(original_url):
        status = "redirected"
    elif 200 <= int(http_status) < 300:
        status = "ok"
    else:
        status = "blocked_or_unknown"

    return {
        "url": original_url,
        "status": status,
        "final_url": final_url,
        "http_status": http_status,
        "checked_at": checked_at,
    }

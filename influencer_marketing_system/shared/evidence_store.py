"""Structured creator evidence persistence with legacy link compatibility."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .utils import read_jsonl, write_jsonl


EVIDENCE_STATUSES = {"unverified", "verified", "rejected"}
EVIDENCE_FIELDS = (
    "evidence_id",
    "creator_id",
    "url",
    "title",
    "platform",
    "content_type",
    "views",
    "likes",
    "comments",
    "shares",
    "engagement_rate",
    "published_at",
    "source",
    "confidence",
    "captured_at",
    "status",
)
_INTEGER_FIELDS = {"views", "likes", "comments", "shares"}
_FLOAT_FIELDS = {"engagement_rate", "confidence"}


def _unknown_if_blank(value: Any) -> Any:
    return None if value in (None, "") else value


def _number_or_unknown(value: Any, *, integer: bool) -> Optional[int | float]:
    value = _unknown_if_blank(value)
    if value is None:
        return None
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return int(number) if integer else number


def _evidence_id(record: Dict[str, Any]) -> str:
    creator_id = str(record.get("creator_id") or "").strip().lower()
    url = str(record.get("url") or "").strip().lower()
    if url:
        identity = f"{creator_id}|{url}"
    else:
        identity = "|".join(
            str(record.get(field) or "").strip().lower()
            for field in ("creator_id", "title", "published_at")
        )
    return f"evidence_{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:20]}"


def normalize_evidence_record(
    record: Dict[str, Any],
    *,
    creator_id: str = "",
    captured_at: str = "",
) -> Dict[str, Any]:
    """Return a stable evidence record while preserving unknown values as null."""
    raw = dict(record)
    normalized: Dict[str, Any] = {}
    normalized["creator_id"] = str(raw.get("creator_id") or creator_id).strip()
    normalized["url"] = str(raw.get("url") or raw.get("evidence_url") or "").strip()
    normalized["title"] = str(raw.get("title") or "").strip()
    normalized["platform"] = str(raw.get("platform") or "").strip().lower()
    normalized["content_type"] = str(raw.get("content_type") or "").strip()
    for field in _INTEGER_FIELDS:
        normalized[field] = _number_or_unknown(raw.get(field), integer=True)
    for field in _FLOAT_FIELDS:
        normalized[field] = _number_or_unknown(raw.get(field), integer=False)
    normalized["published_at"] = _unknown_if_blank(raw.get("published_at"))
    normalized["source"] = str(raw.get("source") or "").strip()
    normalized["captured_at"] = str(raw.get("captured_at") or captured_at or "").strip()
    status = str(raw.get("status") or "unverified").strip().lower()
    normalized["status"] = status if status in EVIDENCE_STATUSES else "unverified"
    normalized["evidence_id"] = str(raw.get("evidence_id") or "").strip() or _evidence_id(normalized)
    return {field: normalized.get(field) for field in EVIDENCE_FIELDS}


def legacy_evidence_records(creator: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Convert legacy evidence_links into minimal structured records."""
    links = creator.get("evidence_links") or []
    if isinstance(links, str):
        links = [part.strip() for part in links.split("|") if part.strip()]
    captured_at = str(
        creator.get("collected_at") or creator.get("updated_at") or ""
    ).strip()
    return [
        normalize_evidence_record(
            {
                "creator_id": creator.get("creator_id"),
                "url": link,
                "platform": creator.get("platform"),
                "source": "legacy_evidence_links",
                "captured_at": captured_at,
                "status": "unverified",
            }
        )
        for link in links
        if str(link or "").strip()
    ]


def merge_evidence_records(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate evidence and refresh only fields supplied by newer records."""
    merged: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for raw in records:
        record = normalize_evidence_record(raw)
        key = record["evidence_id"]
        if key not in merged:
            merged[key] = record
            order.append(key)
            continue
        current = merged[key]
        for field, value in record.items():
            if field == "evidence_id" or value in (None, ""):
                continue
            if field == "status" and value == "unverified" and current.get(field) in {
                "verified",
                "rejected",
            }:
                continue
            current[field] = value
    return [merged[key] for key in order]


class EvidenceStore:
    """JSONL-backed structured evidence store."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self, *, creator_id: str = "", status: str = "") -> List[Dict[str, Any]]:
        rows = merge_evidence_records(read_jsonl(self.path))
        if creator_id:
            rows = [row for row in rows if row.get("creator_id") == creator_id]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        return rows

    def save(self, records: Iterable[Dict[str, Any]]) -> Path:
        write_jsonl(self.path, merge_evidence_records(records))
        return self.path

    def upsert(self, records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        captured_at = datetime.now(timezone.utc).isoformat()
        incoming = [normalize_evidence_record(row, captured_at=captured_at) for row in records]
        merged = merge_evidence_records([*self.load(), *incoming])
        self.save(merged)
        return merged

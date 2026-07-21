"""Unified data store interface for the Influencer Marketing System.

Provides typed read/write operations for all data files in the system,
with automatic path resolution relative to the data/ directory.
"""


import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from urllib.parse import urlparse

from .models import (
    AnalysisResult,
    ContentMetric,
    CreatorProfile,
    OutreachCandidate,
)
from .utils import read_json, read_jsonl, read_tsv, write_json, write_jsonl, write_tsv


# -- Project root resolution
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_DATA_ROOT = _PROJECT_ROOT / "data"

KOL_LIBRARY_FIELDS = [
    "creator_id",
    "name",
    "handle",
    "platform",
    "profile_url",
    "followers",
    "market",
    "content_categories",
    "account_type",
    "account_type_confidence",
    "account_type_reason",
    "kol_eligibility",
    "target_match_status",
    "target_match_score",
    "target_evidence_coverage",
    "target_match_reasons",
    "target_unknown_fields",
    "targeting_summary",
    "source_pool",
    "source_file",
    "source_query",
    "source",
    "evidence_links",
    "link_status",
    "final_url",
    "http_status",
    "checked_at",
    "needs_review",
    "collected_at",
    "updated_at",
]


def _resolve_path(subpath: Union[str, Path]) -> Path:
    """Resolve a path relative to the data directory."""
    p = Path(subpath)
    if p.is_absolute():
        return p
    return _DATA_ROOT / p


class DataStore:
    """Typed interface for reading and writing data files.

    Usage:
        store = DataStore(data_root=Path("data"))
        profiles = store.load_creator_profiles()
        store.save_creator_profiles(profiles)
    """

    def __init__(self, data_root: Optional[Path] = None):
        self.root = data_root or _DATA_ROOT
        self.raw = self.root / "raw"
        self.processed = self.root / "processed"
        self.reports = self.root / "reports"

    # ---- Creator Profiles ----

    def load_creator_profiles(self, path: Optional[Path] = None) -> List[CreatorProfile]:
        """Load creator profiles from TSV."""
        file_path = path or self.processed / "creator_profiles.tsv"
        rows = read_tsv(file_path)
        return [CreatorProfile.from_dict(r) for r in rows]

    def save_creator_profiles(self, profiles: List[CreatorProfile], path: Optional[Path] = None) -> Path:
        """Save creator profiles to TSV."""
        file_path = path or self.processed / "creator_profiles.tsv"
        write_tsv(file_path, [p.to_dict() for p in profiles])
        return file_path

    # ---- KOL Historical Library and Discovery Candidates ----

    def load_historical_library(self, path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Load retained historical KOL records."""
        from influencer_marketing_system.shared.kol_search_store import read_kol_records

        return read_kol_records(path or self.processed / "historical_library.tsv")

    def save_historical_library(self, rows: List[Dict[str, Any]], path: Optional[Path] = None) -> Path:
        """Save historical KOL records without changing creator_profiles.tsv."""
        from influencer_marketing_system.shared.kol_search_store import write_kol_records

        file_path = path or self.processed / "historical_library.tsv"
        write_kol_records(file_path, rows)
        return file_path

    def upsert_historical_library(
        self,
        rows: List[Union[CreatorProfile, Dict[str, Any]]],
        *,
        source_file: str = "",
        source_query: str = "",
        path: Optional[Path] = None,
    ) -> Path:
        """Merge rows into the retained historical library by stable creator key."""
        from influencer_marketing_system.shared.kol_search_store import KOLSearchStore

        file_path = path or self.processed / "historical_library.tsv"
        store = KOLSearchStore(
            data_root=self.root,
            historical_path=file_path,
            discovery_path=self.processed / "discovery_candidates.tsv",
        )
        normalized_rows = [row.to_dict() if hasattr(row, "to_dict") else dict(row) for row in rows]
        store.upsert_historical_records(
            normalized_rows,
            source_pool="historical",
            source_file=source_file,
            source_query=source_query,
            needs_review=False,
        )
        return file_path

    def ensure_historical_library_from_profiles(self) -> Path:
        """Bootstrap the historical library from existing creator_profiles.tsv if empty."""
        file_path = self.processed / "historical_library.tsv"
        if self.load_historical_library(file_path):
            return file_path
        profiles = self.load_creator_profiles()
        return self.upsert_historical_library(
            profiles,
            source_file="processed/creator_profiles.tsv",
            source_query="bootstrap_existing_profiles",
            path=file_path,
        )

    def load_discovery_candidates(self, path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Load newly discovered KOL candidates that have not been promoted to history."""
        from influencer_marketing_system.shared.kol_search_store import read_kol_records

        return read_kol_records(path or self.processed / "discovery_candidates.tsv")

    def save_discovery_candidates(self, rows: List[Dict[str, Any]], path: Optional[Path] = None) -> Path:
        """Save the discovery candidate pool."""
        from influencer_marketing_system.shared.kol_search_store import write_kol_records

        file_path = path or self.processed / "discovery_candidates.tsv"
        write_kol_records(file_path, rows)
        return file_path

    def upsert_discovery_candidates(
        self,
        rows: List[Union[CreatorProfile, Dict[str, Any]]],
        *,
        source_file: str = "",
        source_query: str = "",
        path: Optional[Path] = None,
    ) -> Path:
        """Merge rows into the new-discovery pool, separate from historical records."""
        from influencer_marketing_system.shared.kol_search_store import KOLSearchStore

        file_path = path or self.processed / "discovery_candidates.tsv"
        store = KOLSearchStore(
            data_root=self.root,
            historical_path=self.processed / "historical_library.tsv",
            discovery_path=file_path,
        )
        normalized_rows = [row.to_dict() if hasattr(row, "to_dict") else dict(row) for row in rows]
        store.upsert_discovery_candidates(
            normalized_rows,
            source_pool="discovery",
            source_file=source_file,
            source_query=source_query,
            needs_review=True,
        )
        return file_path

    def validate_profile_link(
        self,
        url: str,
        *,
        request_get: Any = None,
        timeout: int = 8,
    ) -> Dict[str, Any]:
        """Validate a creator profile URL and return a compact status row."""
        from influencer_marketing_system.shared.kol_search_store import validate_link

        result = validate_link(url, request_fn=request_get, timeout=timeout)
        return {
            "link_status": result["status"],
            "final_url": result["final_url"],
            "http_status": "" if result["http_status"] is None else str(result["http_status"]),
            "checked_at": result["checked_at"],
        }

    def _load_kol_rows(self, path: Path) -> List[Dict[str, Any]]:
        rows = read_tsv(path)
        return [self._normalize_kol_row(row, row.get("source_pool") or "historical") for row in rows]

    def _normalize_kol_row(
        self,
        row: Union[CreatorProfile, Dict[str, Any]],
        source_pool: str,
        *,
        source_file: str = "",
        source_query: str = "",
        needs_review: bool | None = None,
    ) -> Dict[str, Any]:
        data = row.to_dict() if hasattr(row, "to_dict") else dict(row)
        evidence = data.get("evidence_links", "")
        if isinstance(evidence, list):
            evidence = "|".join(str(v) for v in evidence if v)
        categories = data.get("content_categories", "")
        if isinstance(categories, list):
            categories = "|".join(str(v) for v in categories if v)
        updated_at = data.get("updated_at") or datetime.now().isoformat(timespec="seconds")
        normalized = {
            "creator_id": data.get("creator_id", ""),
            "name": data.get("name", ""),
            "handle": data.get("handle", ""),
            "platform": str(data.get("platform", "")).lower(),
            "profile_url": data.get("profile_url", ""),
            "followers": data.get("followers", ""),
            "market": data.get("market", ""),
            "content_categories": categories,
            "account_type": data.get("account_type", "unknown"),
            "account_type_confidence": data.get("account_type_confidence", ""),
            "account_type_reason": data.get("account_type_reason", ""),
            "kol_eligibility": data.get("kol_eligibility", "needs_review"),
            "target_match_status": data.get("target_match_status", ""),
            "target_match_score": data.get("target_match_score", ""),
            "target_evidence_coverage": data.get("target_evidence_coverage", ""),
            "target_match_reasons": data.get("target_match_reasons", ""),
            "target_unknown_fields": data.get("target_unknown_fields", ""),
            "targeting_summary": data.get("targeting_summary", ""),
            "source_pool": data.get("source_pool") or source_pool,
            "source_file": data.get("source_file") or source_file,
            "source_query": data.get("source_query") or source_query,
            "source": data.get("source", ""),
            "evidence_links": evidence,
            "link_status": data.get("link_status", ""),
            "final_url": data.get("final_url", ""),
            "http_status": data.get("http_status", ""),
            "checked_at": data.get("checked_at", ""),
            "needs_review": data.get("needs_review", needs_review if needs_review is not None else False),
            "collected_at": data.get("collected_at", ""),
            "updated_at": updated_at,
        }
        return {field: "" if normalized.get(field) is None else normalized.get(field, "") for field in KOL_LIBRARY_FIELDS}

    def _merge_kol_rows(
        self,
        existing: List[Dict[str, Any]],
        incoming: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        merged: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []
        for row in existing + incoming:
            key = self._kol_row_key(row)
            if key not in merged:
                merged[key] = dict(row)
                order.append(key)
                continue
            current = merged[key]
            for field in KOL_LIBRARY_FIELDS:
                new_value = row.get(field, "")
                if new_value not in ("", None):
                    current[field] = new_value
            current["updated_at"] = datetime.now().isoformat(timespec="seconds")
        return [merged[key] for key in order]

    def _kol_row_key(self, row: Dict[str, Any]) -> str:
        creator_id = str(row.get("creator_id", "")).strip().lower()
        if creator_id:
            return f"id:{creator_id}"
        profile_url = self._canonical_url_key(str(row.get("profile_url", "")))
        if profile_url:
            return f"url:{profile_url}"
        platform = str(row.get("platform", "")).strip().lower()
        name = str(row.get("name", "")).strip().lower()
        return f"name:{platform}:{name}"

    @staticmethod
    def _canonical_url_key(url: str) -> str:
        if not url:
            return ""
        parsed = urlparse(url.strip())
        host = parsed.netloc.lower().replace("www.", "")
        path = parsed.path.rstrip("/").lower()
        if not host:
            return url.strip().rstrip("/").lower()
        return f"{host}{path}"

    # ---- Content Metrics ----

    def load_content_metrics(self, path: Optional[Path] = None) -> List[ContentMetric]:
        """Load content metrics from JSONL."""
        file_path = path or self.raw / "content_metrics.jsonl"
        rows = read_jsonl(file_path)
        valid_fields = ContentMetric.__dataclass_fields__
        return [ContentMetric(**{k: v for k, v in r.items() if k in valid_fields}) for r in rows]

    def save_content_metrics(self, metrics: List[ContentMetric], path: Optional[Path] = None) -> Path:
        """Save content metrics to JSONL."""
        file_path = path or self.raw / "content_metrics.jsonl"
        write_jsonl(file_path, [m.to_dict() for m in metrics])
        return file_path

    # ---- Analysis Results ----

    def load_analysis_document(self, path: Optional[Path] = None) -> Dict[str, Any]:
        """Load the full Layer 2 analysis document.

        Supports both the current dict-shaped contract and legacy list-shaped
        files by wrapping legacy rows into a document.
        """
        file_path = path or self.processed / "analysis_results.json"
        data = read_json(file_path)
        if not data:
            return {"creator_results": []}
        if isinstance(data, list):
            return {"creator_results": data}
        if isinstance(data, dict):
            data.setdefault("creator_results", [])
            return data
        return {"creator_results": []}

    def load_analysis_results(self, path: Optional[Path] = None) -> List[Dict[str, Any]]:
        """Load normalized per-creator Layer 2 analysis rows."""
        return list(self.load_analysis_document(path).get("creator_results", []))

    def save_analysis_results(self, results: Any, path: Optional[Path] = None) -> Path:
        """Save Layer 2 analysis results.

        Accepts either the full analysis document or a legacy list of rows.
        """
        file_path = path or self.processed / "analysis_results.json"
        if isinstance(results, dict):
            write_json(file_path, results)
        else:
            rows = [r.__dict__ if hasattr(r, "__dict__") else r for r in results]
            write_json(file_path, {"creator_results": rows})
        return file_path

    # ---- Outreach Candidates ----

    def load_candidates(self, path: Optional[Path] = None) -> List[OutreachCandidate]:
        """Load outreach candidates from TSV."""
        file_path = path or self.processed / "outreach_candidates.tsv"
        rows = read_tsv(file_path)
        return [OutreachCandidate(**r) for r in rows]

    def save_candidates(self, candidates: List[OutreachCandidate], path: Optional[Path] = None) -> Path:
        """Save outreach candidates to TSV."""
        file_path = path or self.processed / "outreach_candidates.tsv"
        write_tsv(file_path, [c.__dict__ for c in candidates])
        return file_path

    # ---- Candidate Database (SQLite) ----

    def get_candidate_db_path(self) -> Path:
        """Get the path to the candidate SQLite database."""
        return self.root / "candidates.db"

    def init_candidate_db(self) -> sqlite3.Connection:
        """Initialize the canonical candidate database schema."""
        from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

        db_path = self.get_candidate_db_path()
        CandidateDB(db_path=db_path)
        return sqlite3.connect(str(db_path))

    def upsert_candidate(self, candidate: Union[OutreachCandidate, Dict[str, Any]]) -> None:
        """Insert or update a candidate using the canonical CandidateDB."""
        from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

        data = candidate.__dict__ if hasattr(candidate, "__dict__") else dict(candidate)
        CandidateDB(db_path=self.get_candidate_db_path()).upsert(data)

    def update_candidate_status(self, creator_id: str, new_status: str, notes: str = "") -> bool:
        """Update candidate status and log the change with workflow validation."""
        from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

        return CandidateDB(db_path=self.get_candidate_db_path()).update_status(creator_id, new_status, notes)

    def query_candidates(
        self,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        platform: Optional[str] = None,
        min_score: Optional[float] = None,
    ) -> List[OutreachCandidate]:
        """Query candidates with optional filters through the canonical CandidateDB."""
        from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

        rows = CandidateDB(db_path=self.get_candidate_db_path()).query(
            status=status,
            priority=priority,
            platform=platform,
            min_score=min_score,
        )
        valid_fields = OutreachCandidate.__dataclass_fields__
        return [OutreachCandidate(**{k: v for k, v in row.items() if k in valid_fields}) for row in rows]

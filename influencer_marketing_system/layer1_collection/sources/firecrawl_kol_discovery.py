"""Optional Firecrawl-backed public-web KOL discovery.

Firecrawl is treated as a public evidence source, not as a social-platform database.
It can improve search coverage and page text extraction when configured, while
the rest of L1 remains functional without Firecrawl credentials or a self-host.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from .base import BaseDataSource
from .live_web_kol_discovery import (
    SUPPORTED_PUBLIC_WEB_PLATFORMS,
    build_social_search_queries,
    is_requested_platform_url,
)
from .skill_kol_discovery import DiscoveryEvidence, SkillKOLDiscoverySource


class FirecrawlKOLDiscoverySource(BaseDataSource):
    """Discover creator candidates through Firecrawl search results."""

    platform_key = "firecrawl_kol_discovery"

    def __init__(
        self,
        api_key: Optional[str] = None,
        api_url: Optional[str] = None,
        evidence_parser: Optional[SkillKOLDiscoverySource] = None,
        timeout_sec: int = 30,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get("FIRECRAWL_API_KEY", "")
        self.api_url = (api_url if api_url is not None else os.environ.get("FIRECRAWL_API_URL", "")).rstrip("/")
        if not self.api_url:
            self.api_url = "https://api.firecrawl.dev"
        self.evidence_parser = evidence_parser or SkillKOLDiscoverySource()
        self.timeout_sec = timeout_sec
        self.last_query_diagnostics: list[dict[str, Any]] = []
        self.last_summary: dict[str, Any] = {}

    @property
    def configured(self) -> bool:
        """Return True when cloud credentials or a self-host base URL is configured."""
        if self.api_key:
            return True
        parsed = urllib.parse.urlparse(self.api_url)
        return parsed.hostname in {"localhost", "127.0.0.1", "::1"}

    def search(
        self,
        query: str = "",
        max_results: int = 40,
        platform: str = "instagram",
        market: str = "Global",
    ) -> List[dict[str, Any]]:
        profiles = self.discover_profiles(
            platform=platform,
            market=market,
            queries=[query] if query else None,
            max_results=max_results,
        )
        return [p.to_dict() for p in profiles]

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def discover_profiles(
        self,
        platform: str = "instagram",
        market: str = "Global",
        queries: Optional[list[str]] = None,
        max_results: int = 40,
        results_per_query: int = 10,
    ) -> list[CreatorProfile]:
        platform = platform.lower()
        if platform not in SUPPORTED_PUBLIC_WEB_PLATFORMS:
            raise ValueError(f"unsupported public-web platform: {platform}")
        if queries is None:
            queries = build_social_search_queries(platform=platform, market=market)
        self.last_query_diagnostics = []
        self.last_summary = {
            "status": "ok",
            "configured": self.configured,
            "api_url": self.api_url,
            "query_count": len(queries),
            "candidate_count": 0,
            "warnings": [],
        }
        if not self.configured:
            self.last_summary["status"] = "skipped"
            self.last_summary["warnings"].append(
                "Firecrawl skipped: set FIRECRAWL_API_KEY for cloud or FIRECRAWL_API_URL for self-host."
            )
            return []

        evidence_by_key: dict[str, list[DiscoveryEvidence]] = {}
        query_keys_by_index: dict[int, set[str]] = {}
        for index, query in enumerate(queries, start=1):
            query_diag: dict[str, Any] = {
                "source": self.platform_key,
                "index": index,
                "query": query,
                "search_result_count": 0,
                "candidate_key_count": 0,
                "status": "ok",
            }
            query_keys: set[str] = set()
            try:
                results = self._search_firecrawl(query, platform=platform, limit=results_per_query)
            except Exception as exc:
                query_diag["status"] = "error"
                query_diag["error"] = str(exc)[:180]
                self.last_query_diagnostics.append(query_diag)
                continue
            query_diag["search_result_count"] = len(results)
            for result in results:
                text = (
                    f"{result.get('title', '')} {result.get('description', '')} "
                    f"{result.get('markdown', '')} {result.get('url', '')}"
                )
                evidence = self.evidence_parser._evidence_from_text(
                    text=text,
                    platform=platform,
                    source_file=f"firecrawl:{query}",
                    title=result.get("title", ""),
                    evidence_url=result.get("url", ""),
                    market=market,
                    relationship_type="firecrawl_search",
                    confidence=0.58,
                    observed_or_inferred="Inferred",
                )
                key = self.evidence_parser._dedupe_key(evidence)
                if not key:
                    continue
                query_keys.add(key)
                evidence_by_key.setdefault(key, []).append(evidence)
            query_keys_by_index[index] = query_keys
            self.last_query_diagnostics.append(query_diag)

        profiles: list[CreatorProfile] = []
        viable_keys: set[str] = set()
        for key, rows in evidence_by_key.items():
            profile = self.evidence_parser._merge_evidence(key, rows, target_market=market)
            if not profile:
                continue
            viable_keys.add(key)
            profile.source = "firecrawl_search"
            profile.confidence = 0.66 if profile.profile_url else min(profile.confidence, 0.60)
            profile.bio = f"{profile.bio} | discovery: Firecrawl public web search".strip(" |")
            profiles.append(profile)

        profiles.sort(key=lambda p: (p.confidence, bool(p.profile_url), p.name), reverse=True)
        for row in self.last_query_diagnostics:
            keys = query_keys_by_index.get(row["index"], set())
            row["candidate_key_count"] = len(keys.intersection(viable_keys))
        self.last_summary["candidate_count"] = len(profiles)
        self.last_summary["queries_with_candidates"] = sum(
            1 for row in self.last_query_diagnostics if row.get("candidate_key_count", 0) > 0
        )
        self.last_summary["error_count"] = sum(
            1 for row in self.last_query_diagnostics if row.get("status") == "error"
        )
        return profiles[:max_results]

    def _search_firecrawl(
        self,
        query: str,
        limit: int = 10,
        platform: str = "instagram",
    ) -> list[dict[str, str]]:
        endpoint = f"{self.api_url}/v2/search"
        payload = {
            "query": query,
            "limit": limit,
            "scrapeOptions": {"formats": ["markdown"]},
        }
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "lumos-influencer-marketing-system",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_sec) as response:
                response_payload = json.loads(response.read().decode("utf-8", errors="ignore"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")[:180]
            raise RuntimeError(f"Firecrawl HTTP {exc.code}: {detail}") from exc
        return self._normalize_results(response_payload, platform=platform)

    def _normalize_results(self, payload: Any, platform: str = "instagram") -> list[dict[str, str]]:
        domain = SUPPORTED_PUBLIC_WEB_PLATFORMS.get(platform.lower())
        if not domain:
            return []
        rows = payload.get("data", payload) if isinstance(payload, dict) else payload
        if isinstance(rows, dict):
            rows = rows.get("results", [])
        if not isinstance(rows, list):
            return []

        normalized: list[dict[str, str]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or row.get("sourceURL") or row.get("sourceUrl") or "").strip()
            title = str(row.get("title") or row.get("metadata", {}).get("title") or "").strip()
            description = str(
                row.get("description")
                or row.get("snippet")
                or row.get("summary")
                or row.get("metadata", {}).get("description")
                or ""
            ).strip()
            markdown = str(row.get("markdown") or row.get("content") or "").strip()
            if not is_requested_platform_url(url, platform):
                continue
            normalized.append(
                {
                    "url": url,
                    "title": title,
                    "description": description,
                    "markdown": markdown[:5000],
                }
            )
        return normalized

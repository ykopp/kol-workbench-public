"""Optional Instagram discovery and profile enrichment through OpenCLI.

OpenCLI reads the user's existing Chrome login session. This adapter never
exports, stores, or asks for Instagram cookies. Recent-feed rows currently do
not include canonical post URLs, so they are used only as classification and
topic signals and are never emitted as ``ContentMetric`` evidence.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable, List

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import extract_handle

from .account_classifier import classify_account
from .base import BaseDataSource


@dataclass(frozen=True)
class OpenCLIResult:
    status: str
    rows: list[dict[str, Any]]
    error_code: str = ""


def _as_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("data", "results", "users", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                return [row for row in value if isinstance(row, dict)]
        return [payload] if payload else []
    return []


def _error_code(message: str) -> str:
    text = (message or "").casefold()
    if "unexpected token '<'" in text or "<!doctype" in text:
        return "schema_drift_or_login_response"
    if "auth_required" in text or "login" in text or "log in" in text:
        return "auth_required"
    if "429" in text or "rate_limit" in text or "too many requests" in text:
        return "rate_limited"
    if "timed out" in text or "timeout" in text:
        return "timeout"
    if "not found" in text or "no such file" in text:
        return "unavailable"
    return "command_error"


class InstagramOpenCLISource(BaseDataSource):
    """Use Agent Reach/OpenCLI as an optional, login-aware Instagram source."""

    platform_key = "instagram_agent_reach_opencli"

    def __init__(
        self,
        *,
        timeout_sec: float = 6.0,
        runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.timeout_sec = max(1.0, float(timeout_sec))
        self.runner = runner or subprocess.run
        self.last_summary: dict[str, Any] = {}
        self._profile_cache: dict[str, dict[str, Any]] = {}
        self._recent_cache: dict[str, list[dict[str, Any]]] = {}

    @staticmethod
    def is_installed() -> bool:
        return shutil.which("opencli") is not None

    def _run(self, args: list[str], *, timeout_sec: float | None = None) -> OpenCLIResult:
        command = ["opencli", "instagram", *args, "-f", "json"]
        try:
            completed = self.runner(
                command,
                capture_output=True,
                text=True,
                timeout=max(1.0, timeout_sec or self.timeout_sec),
            )
        except FileNotFoundError:
            return OpenCLIResult("error", [], "unavailable")
        except subprocess.TimeoutExpired:
            return OpenCLIResult("error", [], "timeout")
        except Exception:
            return OpenCLIResult("error", [], "command_error")

        if completed.returncode != 0:
            message = f"{completed.stdout}\n{completed.stderr}"
            return OpenCLIResult("error", [], _error_code(message))
        try:
            payload = json.loads(completed.stdout or "[]")
        except json.JSONDecodeError:
            return OpenCLIResult(
                "error",
                [],
                _error_code(completed.stdout or completed.stderr or "invalid json"),
            )
        return OpenCLIResult("ok", _as_rows(payload))

    def search(self, query: str, max_results: int = 20) -> List[dict[str, Any]]:
        result = self._run(["search", query, "--limit", str(max(1, min(max_results, 50)))])
        return result.rows

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        handle = extract_handle(profile_url, "instagram") or profile_url.strip().lstrip("@")
        metadata, status = self._profile_metadata(handle)
        if status.status != "ok" or not metadata:
            return CreatorProfile(
                creator_id=f"instagram_{handle.casefold()}",
                handle=handle,
                platform="instagram",
                profile_url=f"https://www.instagram.com/{handle}",
                source=self.platform_key,
                confidence=0.0,
                kol_eligibility="needs_review",
            )
        return self._profile_from_metadata(metadata)

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        # OpenCLI's current Instagram feed output has no canonical post URL.
        # Returning an empty list prevents profile/feed signals becoming fake evidence.
        return []

    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        return []

    def health_check(self) -> dict[str, Any]:
        if not self.is_installed():
            return {
                "platform": self.platform_key,
                "status": "unavailable",
                "message": "OpenCLI is not installed",
            }
        result = self._run(["profile", "instagram"], timeout_sec=min(4.0, self.timeout_sec))
        return {
            "platform": self.platform_key,
            "status": "ok" if result.status == "ok" else result.error_code,
            "message": (
                "OpenCLI Instagram session is reachable"
                if result.status == "ok"
                else "OpenCLI is installed but Instagram session access needs review"
            ),
        }

    def _profile_metadata(
        self,
        handle: str,
        *,
        timeout_sec: float | None = None,
    ) -> tuple[dict[str, Any], OpenCLIResult]:
        key = handle.strip().lstrip("@").casefold()
        if key in self._profile_cache:
            return self._profile_cache[key], OpenCLIResult("ok", [self._profile_cache[key]])
        result = self._run(["profile", key], timeout_sec=timeout_sec)
        metadata = result.rows[0] if result.rows else {}
        if metadata:
            self._profile_cache[key] = metadata
        return metadata, result

    def _recent_signals(
        self,
        handle: str,
        *,
        max_items: int = 6,
        timeout_sec: float | None = None,
    ) -> tuple[list[dict[str, Any]], OpenCLIResult]:
        key = handle.strip().lstrip("@").casefold()
        if key in self._recent_cache:
            rows = self._recent_cache[key]
            return rows, OpenCLIResult("ok", rows)
        result = self._run(
            ["user", key, "--limit", str(max(1, min(max_items, 12)))],
            timeout_sec=timeout_sec,
        )
        if result.status == "ok":
            self._recent_cache[key] = result.rows
        return result.rows, result

    def _profile_from_metadata(
        self,
        metadata: dict[str, Any],
        *,
        market: str = "",
        recent_rows: Iterable[dict[str, Any]] = (),
        relevance_terms: Iterable[str] = (),
    ) -> CreatorProfile:
        handle = str(metadata.get("username") or "").strip().lstrip("@")
        profile_url = str(metadata.get("url") or f"https://www.instagram.com/{handle}").strip()
        recent_rows = list(recent_rows)
        recent_text = " ".join(str(row.get("caption") or "") for row in recent_rows)
        bio = str(metadata.get("bio") or "").strip()
        classification = classify_account(
            name=str(metadata.get("name") or "").strip(),
            handle=handle,
            evidence_text=f"{bio} {recent_text}",
            known_brand_or_official=False,
            allow_person_name=True,
        )
        matched_terms = self._matched_terms(
            f"{metadata.get('name', '')} {handle} {bio} {recent_text}",
            relevance_terms,
        )
        return CreatorProfile(
            creator_id=f"instagram_{handle.casefold()}",
            name=str(metadata.get("name") or f"@{handle}").strip(),
            handle=handle,
            platform="instagram",
            profile_url=profile_url,
            followers=self._optional_int(metadata.get("followers")),
            total_posts=self._optional_int(metadata.get("posts")),
            market=market,
            content_categories=matched_terms,
            bio=bio,
            account_type=classification.account_type,
            account_type_confidence=classification.confidence,
            account_type_reason=classification.reason,
            kol_eligibility=classification.kol_eligibility,
            collected_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            source=self.platform_key,
            confidence=0.82,
            observed_or_inferred="Observed",
        )

    def discover_profiles(
        self,
        *,
        queries: Iterable[str],
        market: str,
        relevance_terms: Iterable[str],
        max_results: int,
        deadline: float | None = None,
    ) -> tuple[list[CreatorProfile], dict[str, list[str]]]:
        """Find accounts, then require profile/feed topic support before returning them."""
        started = time.monotonic()
        query_rows: list[dict[str, Any]] = []
        accounts: dict[str, dict[str, Any]] = {}
        stop_codes = {"schema_drift_or_login_response", "auth_required", "rate_limited"}
        for query in list(queries)[:2]:
            if deadline is not None and time.monotonic() >= deadline:
                break
            remaining = None if deadline is None else deadline - time.monotonic()
            result = self._run(
                ["search", query, "--limit", str(max(4, min(max_results, 20)))],
                timeout_sec=min(self.timeout_sec, max(1.0, remaining or self.timeout_sec)),
            )
            query_rows.append(
                {
                    "query": query,
                    "status": result.status,
                    "result_count": len(result.rows),
                    "error_code": result.error_code,
                }
            )
            for row in result.rows:
                handle = str(row.get("username") or "").strip().lstrip("@").casefold()
                if handle:
                    accounts.setdefault(handle, row)
            if result.error_code in stop_codes:
                break

        profiles: list[CreatorProfile] = []
        evidence_links: dict[str, list[str]] = {}
        profile_errors: dict[str, int] = {}
        recent_signal_count = 0
        for handle in list(accounts)[: max(1, max_results * 2)]:
            if len(profiles) >= max_results:
                break
            if deadline is not None and time.monotonic() >= deadline:
                break
            remaining = None if deadline is None else max(1.0, deadline - time.monotonic())
            metadata, profile_result = self._profile_metadata(
                handle,
                timeout_sec=min(self.timeout_sec, remaining or self.timeout_sec),
            )
            if profile_result.status != "ok" or not metadata:
                code = profile_result.error_code or "profile_unavailable"
                profile_errors[code] = profile_errors.get(code, 0) + 1
                continue
            profile = self._profile_from_metadata(
                metadata,
                market=market,
                relevance_terms=relevance_terms,
            )
            if not profile.content_categories:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining < 1:
                    continue
                recent_rows, recent_result = self._recent_signals(
                    handle,
                    max_items=4,
                    timeout_sec=min(self.timeout_sec, max(1.0, remaining or self.timeout_sec)),
                )
                if recent_result.status != "ok":
                    code = recent_result.error_code or "recent_feed_unavailable"
                    profile_errors[code] = profile_errors.get(code, 0) + 1
                if recent_rows:
                    recent_signal_count += len(recent_rows)
                    profile = self._profile_from_metadata(
                        metadata,
                        market=market,
                        recent_rows=recent_rows,
                        relevance_terms=relevance_terms,
                    )
                if not profile.content_categories:
                    continue
            profiles.append(profile)
            evidence_links[profile.creator_id] = [profile.profile_url]

        search_failed = bool(query_rows) and all(row["status"] == "error" for row in query_rows)
        self.last_summary = {
            "provider": self.platform_key,
            "status": (
                "partial"
                if search_failed and profiles
                else "error"
                if search_failed
                else "ok"
                if profiles
                else "no_results"
            ),
            "query_diagnostics": query_rows,
            "search_result_count": len(accounts),
            "candidate_count": len(profiles),
            "profile_errors": profile_errors,
            "recent_signal_count": recent_signal_count,
            "recent_signals_are_content_evidence": False,
            "elapsed_seconds": round(time.monotonic() - started, 2),
        }
        return profiles, evidence_links

    def enrich_profiles(
        self,
        profiles: Iterable[CreatorProfile],
        *,
        relevance_terms: Iterable[str] = (),
        max_profiles: int = 4,
        deadline: float | None = None,
    ) -> list[CreatorProfile]:
        profiles = list(profiles)
        attempted = 0
        enriched = 0
        recent_signal_count = 0
        errors: dict[str, int] = {}
        for profile in profiles:
            if attempted >= max_profiles:
                break
            if profile.platform != "instagram" or not profile.handle:
                continue
            if deadline is not None and time.monotonic() >= deadline:
                break
            attempted += 1
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining < 1:
                break
            metadata, result = self._profile_metadata(
                profile.handle,
                timeout_sec=(
                    None
                    if remaining is None
                    else min(self.timeout_sec, max(1.0, remaining))
                ),
            )
            if result.status != "ok" or not metadata:
                code = result.error_code or "profile_unavailable"
                errors[code] = errors.get(code, 0) + 1
                continue
            recent_rows: list[dict[str, Any]] = []
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is None or remaining >= 2:
                recent_rows, recent_result = self._recent_signals(
                    profile.handle,
                    timeout_sec=(
                        None
                        if remaining is None
                        else min(self.timeout_sec, max(1.0, remaining))
                    ),
                )
                if recent_result.status == "ok":
                    recent_signal_count += len(recent_rows)
            observed = self._profile_from_metadata(
                metadata,
                market=profile.market,
                recent_rows=recent_rows,
                relevance_terms=relevance_terms,
            )
            profile.name = observed.name or profile.name
            profile.followers = observed.followers if observed.followers is not None else profile.followers
            profile.total_posts = (
                observed.total_posts if observed.total_posts is not None else profile.total_posts
            )
            profile.bio = observed.bio or profile.bio
            profile.content_categories = list(
                dict.fromkeys([*profile.content_categories, *observed.content_categories])
            )
            if observed.kol_eligibility == "excluded" or (
                profile.account_type == "unknown" and observed.account_type != "unknown"
            ):
                profile.account_type = observed.account_type
                profile.account_type_confidence = observed.account_type_confidence
                profile.account_type_reason = observed.account_type_reason
                profile.kol_eligibility = observed.kol_eligibility
            profile.confidence = max(profile.confidence, observed.confidence)
            profile.observed_or_inferred = "Observed"
            if self.platform_key not in profile.source:
                profile.source = (
                    f"{profile.source}+{self.platform_key}" if profile.source else self.platform_key
                )
            enriched += 1

        previous = dict(self.last_summary)
        previous["profile_enrichment"] = {
            "attempted": attempted,
            "enriched": enriched,
            "errors": errors,
            "recent_signal_count": recent_signal_count,
            "recent_signals_are_content_evidence": False,
        }
        self.last_summary = previous
        return profiles

    @staticmethod
    def _matched_terms(text: str, relevance_terms: Iterable[str]) -> list[str]:
        haystack = " ".join((text or "").casefold().split())
        return [
            term
            for term in relevance_terms
            if term and " ".join(str(term).casefold().split()) in haystack
        ]

    @staticmethod
    def _optional_int(value: Any) -> int | None:
        if value in (None, ""):
            return None
        try:
            return int(str(value).replace(",", ""))
        except (TypeError, ValueError):
            return None

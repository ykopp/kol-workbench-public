"""Optional real-browser fallback for public KOL discovery through EgoLite."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, List, Optional

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import extract_handle, parse_compact_number

from .base import BaseDataSource
from .live_web_kol_discovery import (
    LiveWebKOLDiscoverySource,
    SUPPORTED_PUBLIC_WEB_PLATFORMS,
    is_requested_platform_url,
    is_social_content_url,
)
from .skill_kol_discovery import SkillKOLDiscoverySource


_RESULT_MARKER = "__KOL_BROWSER_JSON__"


class EgoBrowserKOLDiscoverySource(BaseDataSource):
    """Use EgoLite's isolated real-browser session after normal sources degrade."""

    platform_key = "ego_browser_google"

    def __init__(
        self,
        evidence_parser: Optional[SkillKOLDiscoverySource] = None,
        timeout_sec: float = 20.0,
        runner: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self.evidence_parser = evidence_parser or SkillKOLDiscoverySource()
        self.timeout_sec = max(3.0, float(timeout_sec))
        self.runner = runner or subprocess.run
        self.last_query_diagnostics: list[dict[str, Any]] = []
        self.last_evidence_links: dict[str, list[str]] = {}
        self.last_excluded_profiles: list[CreatorProfile] = []
        self.last_summary: dict[str, Any] = {}

    @staticmethod
    def executable() -> str:
        return shutil.which("ego-browser") or ""

    @classmethod
    def is_installed(cls) -> bool:
        return bool(cls.executable())

    def search(
        self,
        query: str = "",
        max_results: int = 40,
        platform: str = "instagram",
        market: str = "Global",
    ) -> List[dict[str, Any]]:
        profiles = self.discover_profiles(
            queries=[query] if query else [],
            max_results=max_results,
            platform=platform,
            market=market,
        )
        return [profile.to_dict() for profile in profiles]

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def discover_profiles(
        self,
        *,
        platform: str,
        market: str,
        queries: list[str],
        max_results: int = 40,
        relevance_terms: Optional[list[str]] = None,
        time_budget_sec: Optional[float] = None,
        max_queries: int = 2,
    ) -> list[CreatorProfile]:
        platform = platform.lower()
        if platform not in SUPPORTED_PUBLIC_WEB_PLATFORMS:
            raise ValueError(f"unsupported browser-fallback platform: {platform}")
        query_list = [str(query).strip() for query in queries if str(query).strip()][
            : max(1, min(int(max_queries), 3))
        ]
        budget = max(3.0, min(self.timeout_sec, float(time_budget_sec or self.timeout_sec)))
        self.last_query_diagnostics = []
        self.last_evidence_links = {}
        self.last_excluded_profiles = []
        self.last_summary = {
            "provider": self.platform_key,
            "status": "unavailable" if not self.is_installed() else "running",
            "query_count": len(query_list),
            "candidate_count": 0,
            "error_code": "ego_browser_not_installed" if not self.is_installed() else "",
        }
        if not self.is_installed() or not query_list:
            return []

        started_at = time.monotonic()
        try:
            completed = self.runner(
                [self.executable(), "nodejs"],
                input=self._browser_script(query_list, platform),
                text=True,
                capture_output=True,
                timeout=budget,
                check=False,
                env={**os.environ, "PATH": f"{Path.home() / '.local' / 'bin'}:{os.environ.get('PATH', '')}"},
            )
        except subprocess.TimeoutExpired:
            self.last_summary.update(
                status="error",
                error_code="timeout",
                error=f"EgoLite browser fallback timed out after {budget:.0f} seconds",
                elapsed_seconds=round(time.monotonic() - started_at, 2),
            )
            return []
        except OSError as exc:
            self.last_summary.update(status="error", error_code="unavailable", error=str(exc)[:180])
            return []

        payload = self._parse_payload(f"{completed.stdout}\n{completed.stderr}")
        if payload is None:
            error_text = f"{completed.stderr} {completed.stdout}".strip()
            self.last_summary.update(
                status="error",
                error_code=self._classify_error(error_text),
                error=error_text[-300:] or "EgoLite returned no structured result",
            )
            return []

        rows = []
        for result in payload.get("rows", []):
            if not isinstance(result, dict):
                continue
            url = str(result.get("url") or "").strip()
            if not is_requested_platform_url(url, platform):
                continue
            snippet = str(result.get("snippet") or "").strip()
            row = {
                "url": url,
                "title": str(result.get("title") or "").strip(),
                "snippet": snippet,
                "query": str(result.get("query") or "").strip(),
            }
            if is_social_content_url(url, platform):
                author = self._serp_author_handle(snippet, platform)
                if author:
                    row["creator_handle"] = author
                    row["creator_url"] = (
                        f"https://www.instagram.com/{author}/"
                        if platform == "instagram"
                        else f"https://www.tiktok.com/@{author}"
                    )
            rows.append(row)

        failures = payload.get("failures") if isinstance(payload.get("failures"), list) else []
        for index, query in enumerate(query_list, start=1):
            query_rows = [row for row in rows if row.get("query") in (None, "", query)]
            failure = next(
                (item for item in failures if isinstance(item, dict) and item.get("query") == query),
                None,
            )
            self.last_query_diagnostics.append(
                {
                    "index": index,
                    "query": query,
                    "status": str((failure or {}).get("code") or ("ok" if query_rows else "no_results")),
                    "search_result_count": len(query_rows),
                    "error": str((failure or {}).get("message") or ""),
                    "source": self.platform_key,
                }
            )

        bridge = LiveWebKOLDiscoverySource(evidence_parser=self.evidence_parser, use_ddgs=False)
        profiles = bridge.discover_profiles_from_results(
            rows,
            platform=platform,
            market=market,
            source_label=self.platform_key,
            max_results=max_results,
            relevance_terms=relevance_terms,
        )
        snippets_by_handle = {
            str(row.get("creator_handle") or extract_handle(row["url"], platform)).casefold(): row["snippet"]
            for row in rows
        }
        for profile in profiles:
            profile.source = self.platform_key
            profile.confidence = min(max(profile.confidence, 0.58), 0.64)
            snippet = snippets_by_handle.get(profile.handle.lstrip("@").casefold(), "")
            follower_match = re.search(
                r"([\d.,]+\s*[KMB]?)\s*\+?\s*followers\b",
                snippet,
                flags=re.I,
            )
            followers = parse_compact_number(follower_match.group(1)) if follower_match else None
            if followers is not None and profile.followers is None:
                profile.followers = followers

        self.last_evidence_links = bridge.last_evidence_links
        self.last_excluded_profiles = bridge.last_excluded_profiles
        failure_codes = {str(item.get("code")) for item in failures if isinstance(item, dict)}
        status = "ok" if profiles and not failures else "partial" if profiles else next(iter(failure_codes), "no_results")
        self.last_summary.update(
            status=status,
            candidate_count=len(profiles),
            result_count=len(rows),
            error_code=next(iter(failure_codes), ""),
            elapsed_seconds=round(time.monotonic() - started_at, 2),
        )
        return profiles[:max_results]

    @staticmethod
    def _serp_author_handle(snippet: str, platform: str) -> str:
        label = "Instagram" if platform == "instagram" else "TikTok"
        match = re.search(
            rf"{label}\s*(?:\u00b7|\||-)\s*@?([A-Za-z0-9._]+)",
            snippet or "",
            flags=re.I,
        )
        return match.group(1).strip(".") if match else ""

    @staticmethod
    def _parse_payload(stdout: str) -> Optional[dict[str, Any]]:
        for line in reversed((stdout or "").splitlines()):
            if _RESULT_MARKER not in line:
                continue
            try:
                payload = json.loads(line.split(_RESULT_MARKER, 1)[1])
            except json.JSONDecodeError:
                return None
            return payload if isinstance(payload, dict) else None
        return None

    @staticmethod
    def _classify_error(text: str) -> str:
        lowered = (text or "").casefold()
        if "user is controlling" in lowered or "not assigned" in lowered:
            return "user_control_required"
        if any(token in lowered for token in ("captcha", "unusual traffic", "verify you are human")):
            return "captcha"
        if "timed out" in lowered or "timeout" in lowered:
            return "timeout"
        return "provider_error"

    @staticmethod
    def _browser_script(queries: list[str], platform: str) -> str:
        domain = SUPPORTED_PUBLIC_WEB_PLATFORMS[platform]
        return f"""
const queries = {json.dumps(queries, ensure_ascii=True)}
const domain = {json.dumps(domain)}
const rows = []
const failures = []
const openedTabs = []
const task = await useOrCreateTaskSpace('KOL Workbench browser fallback')
for (const query of queries) {{
  let tab = null
  try {{
    const url = 'https://www.google.com/search?hl=en&q=' + encodeURIComponent(query)
    tab = await openOrReuseTab(url, {{ wait: true, timeout: 12 }})
    openedTabs.push(tab.targetId || tab.id)
    await waitForElement('h3', {{ timeout: 6 }}).catch(() => {{}})
    const page = await js(String.raw`(() => ({{title: document.title, body: (document.body?.innerText || '').slice(0, 5000)}}))()`)
    const blockText = ((page?.title || '') + ' ' + (page?.body || '')).toLowerCase()
    if (/captcha|unusual traffic|verify you are human|before you continue/.test(blockText)) {{
      failures.push({{query, code: 'captcha', message: 'Browser search requires manual verification'}})
      continue
    }}
    const extracted = await js(String.raw`(() => [...document.querySelectorAll('a[href]')]
      .filter(a => a.querySelector('h3'))
      .map(a => ({{
        url: a.href,
        title: (a.querySelector('h3')?.innerText || '').trim(),
        snippet: (a.closest('[data-snhf],[data-hveid]')?.innerText || a.parentElement?.parentElement?.innerText || '').trim().slice(0, 800)
      }}))
      .filter(row => row.url.includes({json.dumps(domain)}))
      .slice(0, 15))()`)
    for (const row of extracted) rows.push({{...row, query}})
  }} catch (error) {{
    const message = String(error?.message || error)
    const code = /user is controlling|not assigned/i.test(message) ? 'user_control_required' : /timeout/i.test(message) ? 'timeout' : 'provider_error'
    failures.push({{query, code, message: message.slice(0, 240)}})
  }}
}}
cliLog('{_RESULT_MARKER}' + JSON.stringify({{rows, failures}}))
for (const targetId of openedTabs.reverse()) {{
  await closeTab(targetId).catch(() => {{}})
}}
"""

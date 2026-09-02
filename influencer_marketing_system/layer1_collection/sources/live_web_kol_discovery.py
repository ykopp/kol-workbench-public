"""Live public-web KOL discovery.

This source uses search-engine result pages to discover public creator handles.
It deliberately avoids logged-in social-platform scraping. The output is a seed
pool with evidence URLs and confidence labels for later metric enrichment.
"""

from __future__ import annotations

import html
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import extract_handle
from .base import BaseDataSource
from .skill_kol_discovery import DiscoveryEvidence, SkillKOLDiscoverySource


DEFAULT_INSTAGRAM_QUERIES = (
    'site:instagram.com "bike commuter" creator',
    'site:instagram.com "urban cycling" "helmet"',
    'site:instagram.com "bike safety" "helmet"',
    'site:instagram.com "smart helmet" cycling',
    'site:instagram.com "e-bike" "helmet" creator',
    'site:instagram.com "bikelife" "helmet review"',
    'site:instagram.com "Lumos helmet" review',
    'site:instagram.com "Unit 1" helmet review',
    'site:instagram.com "Sena" "bike helmet"',
    'site:instagram.com "LIVALL" helmet review',
)

SUPPORTED_PUBLIC_WEB_PLATFORMS = {
    "instagram": "instagram.com",
    "tiktok": "tiktok.com",
}

PUBLIC_SEARCH_DOMAINS = {
    **SUPPORTED_PUBLIC_WEB_PLATFORMS,
    "youtube": "youtube.com",
}


def is_requested_platform_url(url: str, platform: str) -> bool:
    """Return whether a URL belongs to the requested social platform."""
    domain = PUBLIC_SEARCH_DOMAINS.get(platform.lower())
    if not domain:
        return False
    hostname = (urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    return hostname == domain or hostname.endswith(f".{domain}")


def is_social_content_url(url: str, platform: str) -> bool:
    """Return whether a social URL points to a concrete post or video."""
    path = urllib.parse.urlparse(str(url or "")).path.lower()
    if platform == "instagram":
        return any(marker in path for marker in ("/p/", "/reel/", "/reels/", "/tv/"))
    if platform == "tiktok":
        return "/video/" in path
    return False


DEFAULT_CATEGORY_TERMS = (
    "bike commuter",
    "urban cycling",
    "bike safety",
    "smart helmet",
    "e-bike helmet",
    "bikelife",
    "cycling gear",
    "micromobility",
)

DEFAULT_SCENE_TERMS = (
    "car free commute",
    "family biking",
    "everyday carry cycling",
    "sustainable transport",
    "city ride",
)

DEFAULT_COMPETITOR_TERMS = (
    "Lumos helmet",
    "Unit 1 helmet",
    "Sena bike helmet",
    "LIVALL helmet",
    "Thousand helmet",
)

DEFAULT_MARKET_TERMS = {
    "north america": ("USA", "Canada", "New York", "California", "Toronto", "Vancouver"),
    "global": ("creator", "review", "cycling"),
}


def build_instagram_search_queries(
    market: str = "Global",
    category_terms: Optional[list[str]] = None,
    scene_terms: Optional[list[str]] = None,
    competitor_terms: Optional[list[str]] = None,
    max_queries: int = 30,
) -> list[str]:
    """Build free web-search queries for Instagram creator discovery."""
    return build_social_search_queries(
        platform="instagram",
        market=market,
        category_terms=category_terms,
        scene_terms=scene_terms,
        competitor_terms=competitor_terms,
        max_queries=max_queries,
    )


def build_tiktok_search_queries(
    market: str = "Global",
    category_terms: Optional[list[str]] = None,
    scene_terms: Optional[list[str]] = None,
    competitor_terms: Optional[list[str]] = None,
    max_queries: int = 30,
) -> list[str]:
    """Build free public-web queries for TikTok creator discovery."""
    return build_social_search_queries(
        platform="tiktok",
        market=market,
        category_terms=category_terms,
        scene_terms=scene_terms,
        competitor_terms=competitor_terms,
        max_queries=max_queries,
    )


def build_social_search_queries(
    platform: str,
    market: str = "Global",
    category_terms: Optional[list[str]] = None,
    scene_terms: Optional[list[str]] = None,
    competitor_terms: Optional[list[str]] = None,
    max_queries: int = 30,
) -> list[str]:
    """Build evidence-oriented web queries for a supported social platform."""
    platform = platform.lower()
    domain = SUPPORTED_PUBLIC_WEB_PLATFORMS.get(platform)
    if not domain:
        raise ValueError(f"unsupported public-web platform: {platform}")
    category_terms = list(DEFAULT_CATEGORY_TERMS) if category_terms is None else category_terms
    scene_terms = list(DEFAULT_SCENE_TERMS) if scene_terms is None else scene_terms
    competitor_terms = list(DEFAULT_COMPETITOR_TERMS) if competitor_terms is None else competitor_terms
    market_key = (market or "global").lower()
    market_terms = DEFAULT_MARKET_TERMS.get(market_key, DEFAULT_MARKET_TERMS["global"])

    queries: list[str] = []
    for term in category_terms:
        queries.append(f'site:{domain} "{term}" creator')
        for market_term in market_terms[:2]:
            queries.append(f'site:{domain} "{term}" "{market_term}"')
    for term in scene_terms:
        path = "reel" if platform == "instagram" else "@"
        queries.append(f'site:{domain}/{path} "{term}"')
    for term in competitor_terms:
        queries.append(f'site:{domain} "{term}" review')
        path = "reel" if platform == "instagram" else "@"
        queries.append(f'site:{domain}/{path} "{term}"')

    seen = set()
    unique = []
    for query in queries:
        if query in seen:
            continue
        seen.add(query)
        unique.append(query)
    return unique[:max_queries]


class LiveWebKOLDiscoverySource(BaseDataSource):
    """Discover public social creators through search-engine result pages."""

    platform_key = "live_web_kol_discovery"

    def __init__(
        self,
        fetcher: Optional[Callable[[str], str]] = None,
        evidence_parser: Optional[SkillKOLDiscoverySource] = None,
        timeout_sec: int = 12,
        use_ddgs: Optional[bool] = None,
    ):
        self._custom_fetcher = fetcher
        self.fetcher = fetcher or self._fetch_search_html
        self.evidence_parser = evidence_parser or SkillKOLDiscoverySource()
        self.timeout_sec = timeout_sec
        self.use_ddgs = fetcher is None if use_ddgs is None else use_ddgs
        self.last_query_diagnostics: list[dict[str, Any]] = []
        self.last_evidence_links: dict[str, list[str]] = {}
        self.last_excluded_profiles: list[CreatorProfile] = []
        self.last_budget_exhausted = False
        self._query_timeout_sec = float(timeout_sec)
        self._last_provider_error: tuple[str, str] | None = None

    def search(
        self,
        query: str = "",
        max_results: int = 40,
        platform: str = "instagram",
        market: str = "Global",
    ) -> List[dict[str, Any]]:
        queries = [query] if query else build_social_search_queries(platform=platform, market=market)
        profiles = self.discover_profiles(
            platform=platform,
            market=market,
            queries=queries,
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
        relevance_terms: Optional[list[str]] = None,
        time_budget_sec: float | None = None,
        progress_callback: Optional[Callable[[dict[str, Any]], None]] = None,
        parallel_queries: int = 1,
    ) -> list[CreatorProfile]:
        platform = platform.lower()
        if platform not in SUPPORTED_PUBLIC_WEB_PLATFORMS:
            raise ValueError(f"unsupported public-web platform: {platform}")
        if queries is None:
            queries = build_social_search_queries(platform=platform, market=market)
        evidence_by_key: dict[str, list[DiscoveryEvidence]] = {}
        query_keys_by_index: dict[int, set[str]] = {}
        self.last_query_diagnostics = []
        self.last_evidence_links = {}
        self.last_excluded_profiles = []
        self.last_budget_exhausted = False
        started_at = time.monotonic()
        deadline = (
            started_at + max(0.1, float(time_budget_sec))
            if time_budget_sec is not None
            else None
        )
        query_list = list(queries)
        # Network work stays sequential so returning from the time budget also
        # means no uncancellable search threads remain in the background.
        parallel_queries = 1
        search_outcomes: dict[int, tuple[list[dict[str, str]], str]] = {}

        def search_one(index: int, query: str) -> tuple[int, list[dict[str, str]], str]:
            remaining = deadline - time.monotonic() if deadline is not None else None
            if remaining is not None and remaining <= 0:
                return index, [], (
                    f"Search time budget exceeded after "
                    f"{max(0.1, float(time_budget_sec or 0)):.0f} seconds"
                )
            query_timeout = (
                max(1.0, min(float(self.timeout_sec), remaining))
                if remaining is not None
                else float(self.timeout_sec)
            )
            if parallel_queries > 1:
                worker = LiveWebKOLDiscoverySource(
                    fetcher=self._custom_fetcher,
                    evidence_parser=self.evidence_parser,
                    timeout_sec=query_timeout,
                    use_ddgs=self.use_ddgs,
                )
            else:
                worker = self
                worker._query_timeout_sec = query_timeout
            results = (
                worker._search_with_ddgs(query, platform=platform, max_results=10)
                if worker.use_ddgs
                else []
            )
            if results:
                return index, results, ""
            if worker._last_provider_error and worker._last_provider_error[0] in {
                "rate_limited",
                "captcha",
                "timeout",
            }:
                code, message = worker._last_provider_error
                return index, [], f"{code}: {message}"
            try:
                search_html = worker.fetcher(query)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                print(f"[L1]   Live web search failed for {query!r}: {exc}", file=sys.stderr)
                code = worker._classify_provider_error(str(exc))
                return index, [], f"{code}: {str(exc)[:180]}"
            block_code = worker._blocked_page_code(search_html)
            if block_code:
                return index, [], f"{block_code}: search provider returned a verification page"
            return index, worker._parse_search_html(search_html, platform=platform), ""

        for index, query in enumerate(query_list, start=1):
            _, results, error = search_one(index, query)
            search_outcomes[index] = (results, error)
            if error.startswith("Search time budget exceeded"):
                self.last_budget_exhausted = True
                break

        for index, query in enumerate(query_list, start=1):
            if index not in search_outcomes:
                self.last_budget_exhausted = True
                self.last_query_diagnostics.append(
                    {
                        "index": index,
                        "query": query,
                        "search_result_count": 0,
                        "candidate_key_count": 0,
                        "status": "error",
                        "error": (
                            f"Search time budget exceeded after "
                            f"{max(0.1, float(time_budget_sec or 0)):.0f} seconds"
                        ),
                    }
                )
                break
            results, search_error = search_outcomes[index]
            query_diag: dict[str, Any] = {
                "index": index,
                "query": query,
                "search_result_count": 0,
                "candidate_key_count": 0,
                "status": "ok",
            }
            query_keys: set[str] = set()
            if search_error:
                query_diag["status"] = "error"
                query_diag["error"] = search_error
                query_diag["error_code"] = search_error.split(":", 1)[0]
                self.last_query_diagnostics.append(query_diag)
                if parallel_queries == 1:
                    self._notify_progress(
                        progress_callback,
                        index=index,
                        total=len(query_list),
                        status="error",
                        candidate_count=len(evidence_by_key),
                    )
                continue
            query_diag["search_result_count"] = len(results)
            if not results:
                query_diag["status"] = "no_results"
            for result in results:
                if not is_requested_platform_url(result.get("url", ""), platform):
                    continue
                if relevance_terms and not self._matches_relevance_terms(result, relevance_terms):
                    continue
                text = f"{result['title']} {result['snippet']} {result['url']}"
                evidence_handle = extract_handle(result["url"], platform)
                evidence = self.evidence_parser._evidence_from_text(
                    text=text,
                    platform=platform,
                    source_file=f"duckduckgo:{query}",
                    title=result["title"],
                    evidence_url=result["url"],
                    handle=evidence_handle,
                    market="",
                    relationship_type="live_web_search",
                    confidence=0.50,
                    observed_or_inferred="Inferred",
                )
                key = self.evidence_parser._dedupe_key(evidence)
                if not key:
                    continue
                query_keys.add(key)
                evidence_by_key.setdefault(key, []).append(evidence)
            query_keys_by_index[index] = query_keys
            self.last_query_diagnostics.append(query_diag)
            if parallel_queries == 1:
                self._notify_progress(
                    progress_callback,
                    index=index,
                    total=len(query_list),
                    status=str(query_diag["status"]),
                    candidate_count=len(evidence_by_key),
                )

        profiles: list[CreatorProfile] = []
        viable_keys: set[str] = set()
        for key, rows in evidence_by_key.items():
            profile = self.evidence_parser._merge_evidence(key, rows, target_market=market)
            if not profile:
                continue
            self.last_evidence_links[profile.creator_id] = list(
                dict.fromkeys(row.evidence_url for row in rows if row.evidence_url)
            )
            profile.source = "live_web_search"
            profile.confidence = 0.62 if profile.profile_url else min(profile.confidence, 0.58)
            if (
                platform in {"instagram", "tiktok"}
                and market
                and market.casefold() != "global"
                and not any(is_social_content_url(row.evidence_url, platform) for row in rows)
            ):
                profile.market = f"{market} / Needs Review"
            if profile.bio:
                profile.bio = f"{profile.bio} | discovery: public web search"
            else:
                profile.bio = "discovery: public web search"
            if profile.kol_eligibility == "excluded":
                self.last_excluded_profiles.append(profile)
            else:
                viable_keys.add(key)
                profiles.append(profile)

        profiles.sort(key=lambda p: (p.confidence, bool(p.profile_url), p.name), reverse=True)
        for row in self.last_query_diagnostics:
            keys = query_keys_by_index.get(row["index"], set())
            row["candidate_key_count"] = len(keys.intersection(viable_keys))
        return profiles[:max_results]

    @staticmethod
    def _notify_progress(
        callback: Optional[Callable[[dict[str, Any]], None]],
        **payload: Any,
    ) -> None:
        if callback is None:
            return
        try:
            callback(payload)
        except Exception:
            return

    def discover_profiles_from_results(
        self,
        results: list[dict[str, str]],
        platform: str = "instagram",
        market: str = "Global",
        source_label: str = "search_results_file",
        max_results: int = 100,
        relevance_terms: Optional[list[str]] = None,
    ) -> list[CreatorProfile]:
        evidence_by_key: dict[str, list[DiscoveryEvidence]] = {}
        self.last_evidence_links = {}
        self.last_excluded_profiles = []
        for result in results:
            if not is_requested_platform_url(result.get("url", ""), platform):
                continue
            if relevance_terms and not self._matches_relevance_terms(result, relevance_terms):
                continue
            text = (
                f"{result.get('title', '')} {result.get('snippet', '')} "
                f"{result.get('url', '')} {result.get('creator_url', '')} "
                f"{result.get('creator_handle', '')}"
            )
            evidence_url = result.get("url", "")
            creator_url = str(result.get("creator_url") or "").strip()
            evidence_handle = str(
                result.get("creator_handle") or extract_handle(evidence_url, platform)
            ).lstrip("@").strip()
            evidence = self.evidence_parser._evidence_from_text(
                text=text,
                platform=platform,
                source_file=source_label,
                title=result.get("title", ""),
                evidence_url=evidence_url,
                handle=evidence_handle,
                market="",
                relationship_type="search_results_file",
                confidence=0.54,
                observed_or_inferred="Inferred",
            )
            if (
                creator_url
                and is_requested_platform_url(creator_url, platform)
                and not is_social_content_url(creator_url, platform)
            ):
                evidence.profile_url = creator_url
            key = self.evidence_parser._dedupe_key(evidence)
            if key:
                evidence_by_key.setdefault(key, []).append(evidence)

        profiles: list[CreatorProfile] = []
        for key, rows in evidence_by_key.items():
            profile = self.evidence_parser._merge_evidence(key, rows, target_market=market)
            if profile:
                self.last_evidence_links[profile.creator_id] = list(
                    dict.fromkeys(row.evidence_url for row in rows if row.evidence_url)
                )
                profile.source = source_label
                profile.confidence = max(profile.confidence, 0.60 if profile.profile_url else profile.confidence)
                if (
                    platform in {"instagram", "tiktok"}
                    and market
                    and market.casefold() != "global"
                    and not any(is_social_content_url(row.evidence_url, platform) for row in rows)
                ):
                    profile.market = f"{market} / Needs Review"
                if profile.kol_eligibility == "excluded":
                    self.last_excluded_profiles.append(profile)
                else:
                    profiles.append(profile)
        profiles.sort(key=lambda p: (p.confidence, bool(p.profile_url), p.name), reverse=True)
        return profiles[:max_results]

    def _matches_relevance_terms(self, result: dict[str, str], terms: list[str]) -> bool:
        """Require topic evidence in the result itself, not only in its search query."""
        text = f"{result.get('title', '')} {result.get('snippet', '')}".lower()
        for term in terms:
            normalized = re.sub(r"\s+", " ", str(term or "").strip().lower())
            if normalized and normalized in text:
                return True
            tokens = [
                token
                for token in re.findall(r"[a-z0-9]+", normalized)
                if len(token) >= 4 and token not in {"review", "creator", "best", "with"}
            ]
            if tokens and all(token in text for token in tokens):
                return True
        return False

    def _search_with_ddgs(
        self,
        query: str,
        max_results: int = 10,
        platform: str = "instagram",
    ) -> list[dict[str, str]]:
        """Use the free ddgs package when installed."""
        try:
            from ddgs import DDGS  # type: ignore
        except Exception:
            return []
        rows: list[dict[str, str]] = []
        self._last_provider_error = None
        if platform.lower() not in PUBLIC_SEARCH_DOMAINS:
            return []
        try:
            try:
                ddgs_context = DDGS(timeout=max(1, int(self._query_timeout_sec)))
            except TypeError:
                ddgs_context = DDGS()
            with ddgs_context as ddgs:
                for result in ddgs.text(query, max_results=max_results):
                    url = result.get("href") or result.get("url") or ""
                    title = result.get("title") or ""
                    snippet = result.get("body") or result.get("snippet") or ""
                    if not is_requested_platform_url(url, platform):
                        continue
                    rows.append({"url": url, "title": title, "snippet": snippet})
        except Exception as exc:
            print(f"[L1]   ddgs search failed for {query!r}: {exc}", file=sys.stderr)
            self._last_provider_error = (self._classify_provider_error(str(exc)), str(exc)[:180])
            return []
        return rows

    @staticmethod
    def _classify_provider_error(message: str) -> str:
        lowered = (message or "").casefold()
        if "429" in lowered or "rate limit" in lowered or "ratelimit" in lowered:
            return "rate_limited"
        if any(token in lowered for token in ("captcha", "verify you are human", "unusual traffic")):
            return "captcha"
        if "timeout" in lowered or "timed out" in lowered:
            return "timeout"
        return "provider_error"

    @staticmethod
    def _blocked_page_code(search_html: str) -> str:
        text = re.sub(r"<[^>]+>", " ", search_html or "").casefold()
        if any(token in text for token in ("unusual traffic", "verify you are human", "captcha")):
            return "captcha"
        if any(token in text for token in ("too many requests", "rate limit exceeded")):
            return "rate_limited"
        if "before you continue to google" in text or "consent.google" in text:
            return "consent_required"
        return ""

    def _fetch_duckduckgo_html(self, query: str) -> str:
        url = "https://duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36"
                )
            },
        )
        with urllib.request.urlopen(req, timeout=self._query_timeout_sec) as resp:
            return resp.read().decode("utf-8", errors="ignore")

    def _fetch_bing_html(self, query: str) -> str:
        url = "https://www.bing.com/search?" + urllib.parse.urlencode({"q": query})
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125 Safari/537.36"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(req, timeout=self._query_timeout_sec) as resp:
            return resp.read().decode("utf-8", errors="ignore")

    def _fetch_search_html(self, query: str) -> str:
        try:
            return self._fetch_bing_html(query)
        except (urllib.error.URLError, TimeoutError, OSError):
            return self._fetch_duckduckgo_html(query)

    def _parse_search_html(self, search_html: str, platform: str = "instagram") -> list[dict[str, str]]:
        rows = self._parse_bing_html(search_html, platform=platform)
        if rows:
            return rows
        return self._parse_duckduckgo_html(search_html, platform=platform)

    def _parse_bing_html(self, search_html: str, platform: str = "instagram") -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        blocks = re.findall(r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>', search_html or "", flags=re.I | re.S)
        for block in blocks:
            link_match = re.search(r"<h2[^>]*>\s*<a[^>]+href=\"([^\"]+)\"[^>]*>(.*?)</a>", block, flags=re.I | re.S)
            if not link_match:
                continue
            url = html.unescape(link_match.group(1))
            title = self._strip_tags(link_match.group(2))
            snippet_match = re.search(r"<p[^>]*>(.*?)</p>", block, flags=re.I | re.S)
            snippet = self._strip_tags(snippet_match.group(1)) if snippet_match else ""
            if url and is_requested_platform_url(url, platform):
                rows.append({"url": url, "title": title, "snippet": snippet})
        return rows

    def _parse_duckduckgo_html(self, search_html: str, platform: str = "instagram") -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        blocks = re.split(r'<div[^>]+class="[^"]*result[^"]*"[^>]*>', search_html or "", flags=re.I)
        for block in blocks:
            link_match = re.search(r'<a[^>]+class="[^"]*result__a[^"]*"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', block, flags=re.I | re.S)
            if not link_match:
                continue
            url = self._unwrap_duckduckgo_url(html.unescape(link_match.group(1)))
            title = self._strip_tags(link_match.group(2))
            snippet_match = re.search(r'<a[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</a>', block, flags=re.I | re.S)
            if not snippet_match:
                snippet_match = re.search(r'<div[^>]+class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</div>', block, flags=re.I | re.S)
            snippet = self._strip_tags(snippet_match.group(1)) if snippet_match else ""
            if url and is_requested_platform_url(url, platform):
                rows.append({"url": url, "title": title, "snippet": snippet})
        return rows

    def _unwrap_duckduckgo_url(self, url: str) -> str:
        if url.startswith("//"):
            url = "https:" + url
        parsed = urllib.parse.urlparse(url)
        params = urllib.parse.parse_qs(parsed.query)
        if "uddg" in params and params["uddg"]:
            return urllib.parse.unquote(params["uddg"][0])
        return url

    def _strip_tags(self, value: str) -> str:
        text = re.sub(r"<[^>]+>", " ", value or "")
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

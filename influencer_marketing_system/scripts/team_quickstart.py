"""Low-cost team entry point for generating a review-ready KOL shortlist."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from influencer_marketing_system.layer1_collection.sources.discovery_quality import summarize_profiles
from influencer_marketing_system.layer1_collection.sources.ego_browser_kol_discovery import (
    EgoBrowserKOLDiscoverySource,
)
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import (
    InstagramFreeEnrichmentSource,
)
from influencer_marketing_system.layer1_collection.sources.instagram_opencli import (
    InstagramOpenCLISource,
)
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import (
    LiveWebKOLDiscoverySource,
    SUPPORTED_PUBLIC_WEB_PLATFORMS,
)
from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import SkillKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.youtube_source import YouTubeDataSource
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.search_run_store import SearchRunStore
from influencer_marketing_system.shared.targeting import (
    CREATOR_TYPES,
    TargetingCriteria,
    evaluate_targeting,
    targeting_query_hints,
)
from influencer_marketing_system.shared.utils import extract_handle, normalize_url, write_json


DEFAULT_DATA_ROOT = _ROOT / "influencer_marketing_system" / "data"
DEFAULT_TOPIC = "smart bike helmet, urban cycling, e-bike safety"
DEFAULT_SEARCH_TIME_BUDGET_SEC = 45.0
TOPIC_ALIASES = {
    "family riding": (
        "family biking",
        "family cycling",
        "cycling with kids",
        "biking with kids",
    ),
    "urban cycling": (
        "bike commuting",
        "bicycle commuting",
        "city cycling",
    ),
    "e-bike safety": (
        "ebike safety",
        "electric bike safety",
    ),
    "smart bike helmet": (
        "smart cycling helmet",
        "connected bike helmet",
    ),
}
SHORTLIST_FIELDS = (
    "creator_id",
    "name",
    "handle",
    "platform",
    "market",
    "profile_url",
    "evidence_url",
    "evidence_type",
    "followers",
    "confidence",
    "content_categories",
    "account_type",
    "account_type_confidence",
    "account_type_reason",
    "kol_eligibility",
    "source",
    "discovery_mode",
    "data_status",
    "recommended_action",
    "target_match_status",
    "target_match_score",
    "target_evidence_coverage",
    "target_match_reasons",
    "target_unknown_fields",
    "targeting_summary",
    "generated_at",
)


@dataclass
class TeamQuickSearchResult:
    rows: list[dict[str, Any]]
    review_rows: list[dict[str, Any]]
    excluded_rows: list[dict[str, Any]]
    csv_path: str
    tsv_path: str
    diagnostics_path: str
    source_mode: str
    from_cache: bool
    queries: list[str]
    warnings: list[str]
    targeting: dict[str, Any]
    run_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_topic_terms(topic: str) -> list[str]:
    """Return a small, stable topic list so free search remains bounded."""
    raw = re.split(r"[,;|\n，；]+", topic or "")
    terms: list[str] = []
    seen: set[str] = set()
    for value in raw:
        term = re.sub(r"\s+", " ", value).strip()
        key = term.lower()
        if not term or key in seen:
            continue
        seen.add(key)
        terms.append(term[:80])
    return (terms or ["smart bike helmet"])[:5]


def expand_topic_terms(topic: str) -> list[str]:
    """Expand a few high-value category phrases without inventing new topics."""
    expanded: list[str] = []
    seen: set[str] = set()
    for term in parse_topic_terms(topic):
        for candidate in (term, *TOPIC_ALIASES.get(term.casefold(), ())):
            normalized = re.sub(r"\s+", " ", candidate).strip()
            key = normalized.casefold()
            if normalized and key not in seen:
                seen.add(key)
                expanded.append(normalized)
    return expanded[:12]


def _topic_query_expressions(topic: str) -> list[str]:
    """Build direct phrase queries because native social search ignores Boolean OR."""
    return [f'"{term}"' for term in expand_topic_terms(topic)]


def build_team_search_queries(
    platform: str,
    market: str,
    topic: str,
    max_queries: int = 6,
    targeting: TargetingCriteria | dict[str, Any] | None = None,
) -> list[str]:
    """Build only topic and market queries, omitting unrelated default pools."""
    platform = platform.strip().lower()
    term_queries = _topic_query_expressions(topic)
    criteria = (
        targeting
        if isinstance(targeting, TargetingCriteria)
        else TargetingCriteria.from_dict(targeting)
    )
    hints = targeting_query_hints(criteria)
    market_term = (market or "Global").strip()

    def role_hint(index: int, default: str = "creator") -> str:
        hint_index = max(0, index - 1)
        return hints[hint_index % len(hints)] if hints else default

    def primary_pairs(default: str = "creator") -> list[tuple[str, str]]:
        if not hints:
            return [(term, default) for term in term_queries]
        pairs = [(term_queries[0], hints[0])]
        if len(term_queries) > 1:
            pairs.append((term_queries[1], hints[0]))
        for index, hint in enumerate(hints[1:], start=1):
            pairs.append((term_queries[min(index, len(term_queries) - 1)], hint))
        pairs.extend(
            (term, role_hint(index, default))
            for index, term in enumerate(term_queries)
        )
        return list(dict.fromkeys(pairs))

    if platform == "youtube":
        market_hints = {
            "north america": "North America USA Canada",
            "united states": "United States USA",
            "canada": "Canada",
            "europe": "Europe",
            "united kingdom": "United Kingdom UK",
            "global": "creator",
        }
        market_query = market_hints.get(market_term.lower(), market_term)
        query_groups = [
            [
                f"{term} {market_query} {role}"
                for term, role in primary_pairs()
            ],
            [
                f"{term} review {role_hint(index, 'reviewer')}"
                for index, term in enumerate(term_queries)
            ],
            [f"{term} YouTube creator" for term in term_queries],
        ]
        queries = list(dict.fromkeys(query for group in query_groups for query in group))
        return queries[: max(1, min(int(max_queries), 12))]

    domain = SUPPORTED_PUBLIC_WEB_PLATFORMS.get(platform)
    if not domain:
        raise ValueError("platform must be youtube, instagram or tiktok")
    path = "reel" if platform == "instagram" else "@"
    market_hints = {
        "north america": '("USA" OR "Canada")',
        "united states": '("USA" OR "United States")',
        "canada": '"Canada"',
        "europe": '"Europe"',
        "united kingdom": '("UK" OR "United Kingdom")',
        "global": '"creator"',
    }
    market_query = market_hints.get(market_term.lower(), f'"{market_term}"')
    primary_queries = [
        f"site:{domain} {term} {market_query} {role}"
        for term, role in primary_pairs()
    ]
    query_groups = [
        primary_queries,
        [
            f"site:{domain} {term} {market_query} {role_hint(index)}"
            for index, term in enumerate(term_queries)
        ],
        [f"site:{domain} {term} {market_query} review" for term in term_queries],
        [
            f"site:{domain}/{path} {term} {market_query} creator"
            for term in term_queries
        ],
    ]
    queries = list(dict.fromkeys(query for group in query_groups for query in group))
    return queries[: max(1, min(int(max_queries), 12))]


def build_ego_browser_queries(
    platform: str,
    market: str,
    topic: str,
    max_queries: int = 2,
) -> list[str]:
    """Build relaxed browser queries after structured public search underperforms."""
    domain = SUPPORTED_PUBLIC_WEB_PLATFORMS.get(platform.strip().lower())
    if not domain:
        return []
    generic = {"best", "creator", "influencer", "review", "reviewer", "with"}
    tokens: list[str] = []
    for term in expand_topic_terms(topic):
        for token in re.findall(r"[a-z0-9]+", term.casefold()):
            if len(token) >= 4 and token not in generic and token not in tokens:
                tokens.append(token)
    if not tokens:
        tokens = ["cycling"]
    topic_pair = " ".join(tokens[:2])
    topic_detail = " ".join(tokens[:3])
    market_hint = {
        "north america": "USA Canada",
        "united states": "USA",
        "canada": "Canada",
        "united kingdom": "UK",
        "global": "",
    }.get((market or "Global").strip().casefold(), (market or "").strip())
    queries = [
        " ".join(part for part in (f"site:{domain}", topic_pair, "creator", market_hint) if part),
        " ".join(part for part in (f"site:{domain}", topic_detail, "creator") if part),
    ]
    return list(dict.fromkeys(queries))[: max(1, min(int(max_queries), 2))]


def ego_browser_relevance_terms(topic: str) -> list[str]:
    """Retain a visible topic gate while allowing broad browser discovery."""
    terms = list(expand_topic_terms(topic))
    generic = {"best", "creator", "influencer", "review", "reviewer", "with"}
    for term in list(terms):
        tokens = [
            token
            for token in re.findall(r"[a-z0-9]+", term.casefold())
            if len(token) >= 4 and token not in generic
        ]
        if len(tokens) >= 2:
            terms.append(" ".join(tokens[:2]))
        terms.extend(tokens)
    return list(dict.fromkeys(terms))[:20]


def simulated_search_results(platform: str, market: str, topic: str, count: int) -> list[dict[str, str]]:
    """Create clearly synthetic SERP rows for an offline pipeline test."""
    terms = parse_topic_terms(topic)
    rows: list[dict[str, str]] = []
    for index in range(1, max(1, min(int(count), 30)) + 1):
        handle = f"lumos_demo_not_real_{index:02d}"
        term = terms[(index - 1) % len(terms)]
        if platform == "youtube":
            url = f"https://www.youtube.com/watch?v=DEMO_NOT_REAL_{index:02d}"
        elif platform == "instagram":
            url = f"https://www.instagram.com/reel/DEMO_NOT_REAL_{index:02d}/"
        else:
            url = f"https://www.tiktok.com/@{handle}/video/900000000000000{index:02d}"
        row = {
            "title": f"@{handle} synthetic {term} review",
            "snippet": f"Simulation only. {market} independent cycling creator reviewing {term}; not a real account.",
            "url": url,
            "query": f"offline simulation: {term}",
        }
        if platform == "youtube":
            row.update(
                {
                    "creator": f"Lumos Demo Not Real {index:02d}",
                    "creator_url": f"https://www.youtube.com/@{handle}",
                    "platform": "youtube",
                }
            )
        rows.append(row)
    return rows


def _matches_topic_evidence(result: dict[str, Any], terms: list[str]) -> bool:
    """Require topic terms in public result evidence, excluding the search query."""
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


def _is_youtube_profile_url(url: str) -> bool:
    return bool(
        re.match(
            r"^https?://(?:www\.)?youtube\.com/(?:@[^/?#]+|channel/[^/?#]+|c/[^/?#]+|user/[^/?#]+)",
            url,
            flags=re.I,
        )
    )


def _enrich_youtube_channel_evidence(
    source: YouTubeDataSource,
    results: list[dict[str, Any]],
) -> int:
    """Add public channel descriptions in parallel without downloading videos."""
    by_url: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        creator_url = str(result.get("creator_url", ""))
        if _is_youtube_profile_url(creator_url):
            by_url.setdefault(creator_url, []).append(result)
    if not by_url:
        return 0

    metadata_by_url: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=min(4, len(by_url))) as executor:
        futures = {
            executor.submit(source.fetch_public_channel_metadata, creator_url): creator_url
            for creator_url in by_url
        }
        for future in as_completed(futures):
            creator_url = futures[future]
            try:
                metadata_by_url[creator_url] = future.result()
            except Exception:
                metadata_by_url[creator_url] = {}

    enriched_count = 0
    for creator_url, matching_results in by_url.items():
        metadata = metadata_by_url.get(creator_url, {})
        if not metadata:
            continue
        enriched_count += 1
        for result in matching_results:
            result["creator"] = metadata.get("name") or result.get("creator", "")
            result["channel_description"] = metadata.get("description", "")
            result["followers"] = metadata.get("followers")
            result["creator_handle"] = metadata.get("creator_handle") or result.get("creator_handle", "")
            canonical_url = metadata.get("creator_url") or metadata.get("channel_url")
            if _is_youtube_profile_url(str(canonical_url or "")):
                result["creator_url"] = canonical_url
    return enriched_count


def _youtube_public_web_fallback(
    query: str,
    *,
    max_results: int,
    timeout_sec: float,
) -> list[dict[str, Any]]:
    """Find public YouTube channel pages when native video search is unavailable."""
    source = LiveWebKOLDiscoverySource(timeout_sec=max(1, int(timeout_sec)))
    source._query_timeout_sec = max(1.0, float(timeout_sec))
    web_query = f"site:youtube.com/@ {query}"
    rows = source._search_with_ddgs(
        web_query,
        platform="youtube",
        max_results=max_results,
    )
    if not rows:
        try:
            search_html = source.fetcher(web_query)
        except (OSError, TimeoutError):
            return []
        rows = source._parse_search_html(search_html, platform="youtube")

    results: list[dict[str, Any]] = []
    for row in rows:
        profile_url = normalize_url(str(row.get("url", "")))
        if not _is_youtube_profile_url(profile_url):
            continue
        title = re.sub(r"\s*[-|]\s*YouTube\s*$", "", str(row.get("title", "")), flags=re.I)
        results.append(
            {
                "title": str(row.get("title", "")),
                "snippet": str(row.get("snippet", "")),
                "url": profile_url,
                "creator_url": profile_url,
                "creator": title,
                "creator_handle": extract_handle(profile_url, "youtube"),
                "discovery_source": "youtube_public_web_fallback",
            }
        )
    return results[:max_results]


def _youtube_profiles_from_results(
    results: list[dict[str, Any]],
    *,
    parser: SkillKOLDiscoverySource,
    market: str,
    source_label: str,
    max_results: int,
    relevance_terms: list[str],
) -> tuple[list[CreatorProfile], list[CreatorProfile], dict[str, list[str]]]:
    """Convert yt-dlp video results into deduplicated creator profiles with evidence."""
    evidence_by_key: dict[str, list[Any]] = {}
    followers_by_key: dict[str, int] = {}
    for result in results:
        if not _matches_topic_evidence(result, relevance_terms):
            continue
        evidence_url = normalize_url(str(result.get("url", "")))
        creator_url = normalize_url(str(result.get("creator_url", "")))
        if not evidence_url or not _is_youtube_profile_url(creator_url):
            continue
        handle = extract_handle(creator_url, "youtube") or str(result.get("creator_handle", "")).lstrip("@")
        evidence = parser._evidence_from_text(
            text=(
                f"{creator_url} {result.get('creator', '')} {result.get('title', '')} "
                f"{result.get('snippet', '')} {result.get('channel_description', '')}"
            ),
            platform="youtube",
            source_file=source_label,
            title=str(result.get("title", "")),
            evidence_url=evidence_url,
            creator_name=str(result.get("creator", "")),
            handle=handle,
            relationship_type="youtube_search",
            confidence=0.68,
            observed_or_inferred="Observed",
        )
        evidence.profile_url = creator_url
        key = parser._dedupe_key(evidence)
        if key:
            evidence_by_key.setdefault(key, []).append(evidence)
            followers = result.get("followers")
            if isinstance(followers, (int, float)) and followers >= 0:
                followers_by_key[key] = max(followers_by_key.get(key, 0), int(followers))

    profiles: list[CreatorProfile] = []
    evidence_links: dict[str, list[str]] = {}
    for key, evidence_rows in evidence_by_key.items():
        profile = parser._merge_evidence(key, evidence_rows, target_market=market)
        if not profile:
            continue
        profile.source = source_label
        profile.confidence = max(profile.confidence, 0.71)
        if key in followers_by_key:
            profile.followers = followers_by_key[key]
        profile.bio = f"{profile.bio} | discovery: free YouTube video search".strip(" |")
        evidence_links[profile.creator_id] = list(
            dict.fromkeys(row.evidence_url for row in evidence_rows if row.evidence_url)
        )
        profiles.append(profile)

    profiles.sort(key=lambda profile: (profile.confidence, bool(profile.profile_url), profile.name), reverse=True)
    eligible = [profile for profile in profiles if profile.kol_eligibility != "excluded"][:max_results]
    excluded = [profile for profile in profiles if profile.kol_eligibility == "excluded"]
    selected_links = {
        profile.creator_id: evidence_links.get(profile.creator_id, [])
        for profile in [*eligible, *excluded]
    }
    return eligible, excluded, selected_links


def _discover_youtube_profiles(
    *,
    queries: list[str],
    market: str,
    relevance_terms: list[str],
    max_results: int,
    parser: SkillKOLDiscoverySource,
    deadline: float | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> tuple[list[CreatorProfile], list[CreatorProfile], dict[str, list[str]], dict[str, Any]]:
    """Run bounded, API-free YouTube searches and retain per-query diagnostics."""
    source = YouTubeDataSource(search_timeout_sec=12, channel_metadata_timeout_sec=6)
    all_results: list[dict[str, Any]] = []
    query_diagnostics: list[dict[str, Any]] = []
    per_query_limit = min(10, max_results)
    enrichment_budget = min(8, max_results)
    budget_exhausted = False
    outcomes: dict[int, tuple[list[dict[str, Any]], str, str, str]] = {}

    def search_one(
        index: int,
        query: str,
    ) -> tuple[int, list[dict[str, Any]], str, str, str]:
        remaining = deadline - time.monotonic() if deadline is not None else None
        if remaining is not None and remaining <= 0:
            return index, [], "error", "Search time budget exceeded", "youtube_yt_dlp"
        timeout = max(1.0, min(12.0, remaining)) if remaining is not None else 12.0
        worker = YouTubeDataSource(
            search_timeout_sec=timeout,
            channel_metadata_timeout_sec=6,
        )
        try:
            batch = worker.search(query=query, max_results=per_query_limit)
        except Exception as exc:
            primary_error = str(exc)[:180]
            fallback_remaining = deadline - time.monotonic() if deadline is not None else 5.0
            fallback_timeout = max(1.0, min(5.0, fallback_remaining))
            fallback = _youtube_public_web_fallback(
                query,
                max_results=per_query_limit,
                timeout_sec=fallback_timeout,
            )
            if fallback:
                return (
                    index,
                    fallback,
                    "fallback_ok",
                    primary_error,
                    "youtube_public_web_fallback",
                )
            return index, [], "error", primary_error, "youtube_yt_dlp"
        return (
            index,
            batch,
            "ok" if batch else "no_results",
            "",
            "youtube_yt_dlp",
        )

    active_queries = list(queries)
    initial_remaining = deadline - time.monotonic() if deadline is not None else None
    worker_count = (
        1
        if max_results == 1 or (initial_remaining is not None and initial_remaining < 1)
        else 3
    )
    if worker_count == 1:
        attempted_queries: list[str] = []
        for index, query in enumerate(active_queries, start=1):
            attempted_queries.append(query)
            _, batch, status, error, source_name = search_one(index, query)
            outcomes[index] = (batch, status, error, source_name)
            if progress_callback is not None:
                try:
                    progress_callback(
                        {
                            "index": index,
                            "total": len(active_queries),
                            "status": status,
                            "candidate_count": len(batch),
                        }
                    )
                except Exception:
                    pass
            has_relevant_channel = any(
                _matches_topic_evidence(result, relevance_terms)
                and _is_youtube_profile_url(str(result.get("creator_url", "")))
                for result in batch
            )
            if has_relevant_channel:
                break
            if deadline is not None and time.monotonic() >= deadline:
                budget_exhausted = True
                break
        active_queries = attempted_queries
    else:
        executor = ThreadPoolExecutor(max_workers=min(worker_count, len(active_queries) or 1))
        futures = {
            executor.submit(search_one, index, query): index
            for index, query in enumerate(active_queries, start=1)
        }
        try:
            timeout = max(0.1, deadline - time.monotonic()) if deadline is not None else None
            for completed, future in enumerate(as_completed(futures, timeout=timeout), start=1):
                index, batch, status, error, source_name = future.result()
                outcomes[index] = (batch, status, error, source_name)
                if progress_callback is not None:
                    try:
                        progress_callback(
                            {
                                "index": completed,
                                "total": len(active_queries),
                                "status": status,
                                "candidate_count": len(all_results) + len(batch),
                            }
                        )
                    except Exception:
                        pass
        except FuturesTimeoutError:
            budget_exhausted = True
        finally:
            for future in futures:
                if not future.done():
                    future.cancel()
            executor.shutdown(wait=False, cancel_futures=True)

    for index, query in enumerate(active_queries, start=1):
        batch, status, error, source_name = outcomes.get(
            index,
            ([], "error", "Search time budget exceeded", "youtube_yt_dlp"),
        )
        all_results.extend(batch)
        diagnostic = {
            "index": index,
            "query": query,
            "search_result_count": len(batch),
            "status": status,
            "source": source_name,
        }
        if error:
            diagnostic["primary_error" if status == "fallback_ok" else "error"] = error
        query_diagnostics.append(diagnostic)

    enrichment_rows: list[dict[str, Any]] = []
    attempted_channel_urls: set[str] = set()
    for result in all_results:
        if not _matches_topic_evidence(result, relevance_terms):
            continue
        creator_url = str(result.get("creator_url", ""))
        if not creator_url or creator_url in attempted_channel_urls:
            continue
        attempted_channel_urls.add(creator_url)
        enrichment_rows.append(result)
        if len(enrichment_rows) >= enrichment_budget:
            break
    remaining_time = deadline - time.monotonic() if deadline is not None else None
    if remaining_time is not None:
        source.channel_metadata_timeout_sec = max(1.0, min(6.0, remaining_time / 2))
    enriched_channel_count = (
        _enrich_youtube_channel_evidence(source, enrichment_rows)
        if enrichment_rows and (remaining_time is None or remaining_time >= 2)
        else 0
    )
    profiles, excluded_profiles, evidence_links = _youtube_profiles_from_results(
        all_results,
        parser=parser,
        market=market,
        source_label="youtube_yt_dlp_or_public_web",
        max_results=max_results,
        relevance_terms=relevance_terms,
    )
    for diagnostic in query_diagnostics:
        diagnostic["candidate_key_count"] = len(profiles)
        diagnostic["excluded_non_kol_count"] = len(excluded_profiles)

    if progress_callback is not None and not outcomes:
        try:
            progress_callback(
                {
                    "index": len(active_queries),
                    "total": len(active_queries),
                    "status": "error",
                    "candidate_count": 0,
                }
            )
        except Exception:
            pass

    if deadline is not None and time.monotonic() >= deadline:
        budget_exhausted = True
    diagnostics = {
        "status": (
            "partial"
            if budget_exhausted and profiles
            else "error"
            if budget_exhausted
            else "ok"
            if profiles
            else "no_results"
        ),
        "input_result_count": len(all_results),
        "candidate_count": len(profiles),
        "excluded_non_kol_count": len(excluded_profiles),
        "channel_metadata_enriched_count": enriched_channel_count,
        "channel_metadata_enrichment_budget": enrichment_budget,
        "public_web_fallback_query_count": sum(
            row.get("status") == "fallback_ok" for row in query_diagnostics
        ),
        "time_budget_exhausted": budget_exhausted,
        "query_diagnostics": query_diagnostics,
    }
    if budget_exhausted:
        diagnostics["error"] = "Search time budget exceeded"
    return profiles, excluded_profiles, evidence_links, diagnostics


def _cache_key(
    platform: str,
    market: str,
    topic: str,
    max_queries: int,
    max_results: int,
    targeting: TargetingCriteria,
    use_opencli_instagram: bool,
    use_ego_browser_fallback: bool,
) -> str:
    payload = json.dumps(
        {
            "schema_version": 7,
            "platform": platform,
            "market": market,
            "topic": parse_topic_terms(topic),
            "max_queries": max_queries,
            "max_results": max_results,
            "targeting": targeting.to_dict(),
            "use_opencli_instagram": use_opencli_instagram,
            "use_ego_browser_fallback": use_ego_browser_fallback,
        },
        ensure_ascii=True,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _read_cache(path: Path, cache_hours: int) -> dict[str, Any] | None:
    if cache_hours <= 0 or not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        generated_at = datetime.fromisoformat(str(payload.get("generated_at", "")))
        if generated_at.tzinfo is None:
            generated_at = generated_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - generated_at > timedelta(hours=cache_hours):
            return None
        if not isinstance(payload.get("rows"), list) or not payload["rows"]:
            return None
        diagnostics = payload.get("diagnostics") or {}
        if str(diagnostics.get("status") or "ok").lower() != "ok":
            return None
        return payload
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _write_table(path: Path, rows: list[dict[str, Any]], delimiter: str, encoding: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SHORTLIST_FIELDS, delimiter=delimiter, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(
            {
                key: f"'{value}" if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
                for key, value in row.items()
            }
            for row in rows
        )


def _shortlist_rows(
    profiles: list[CreatorProfile],
    evidence_links: dict[str, list[str]],
    source_mode: str,
    generated_at: str,
    targeting_results: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for profile in profiles:
        links = [
            link
            for link in evidence_links.get(profile.creator_id, [])
            if not _social_evidence_author_mismatch(profile, link)
        ]
        evidence_url = links[0] if links else profile.profile_url
        is_content_evidence = (
            "/reel/" in evidence_url
            or "/p/" in evidence_url
            or "/tv/" in evidence_url
            or "/video/" in evidence_url
            or "youtube.com/watch" in evidence_url
            or "youtube.com/shorts/" in evidence_url
            or "youtu.be/" in evidence_url
        )
        evidence_type = "content" if is_content_evidence else "profile_only"
        row = {
            "creator_id": _stable_creator_id(profile.platform, profile.to_dict()),
            "name": profile.name,
            "handle": profile.handle,
            "platform": profile.platform,
            "market": profile.market,
            "profile_url": profile.profile_url,
            "evidence_url": evidence_url,
            "evidence_type": evidence_type,
            "followers": "" if profile.followers is None else profile.followers,
            "confidence": round(float(profile.confidence or 0), 2),
            "content_categories": " | ".join(profile.content_categories),
            "account_type": profile.account_type,
            "account_type_confidence": round(float(profile.account_type_confidence or 0), 2),
            "account_type_reason": profile.account_type_reason,
            "kol_eligibility": profile.kol_eligibility,
            "source": profile.source,
            "discovery_mode": source_mode,
            "data_status": (
                "profile_only_needs_content_evidence"
                if evidence_type == "profile_only"
                else "metrics_pending"
                if profile.followers is None
                else "profile_metrics_available"
            ),
            "recommended_action": "verify_evidence_before_outreach",
            "generated_at": generated_at,
        }
        row.update((targeting_results or {}).get(profile.creator_id, {}))
        rows.append(row)
    return rows


def _social_evidence_author_mismatch(profile: CreatorProfile, evidence_url: str) -> bool:
    """Reject social evidence that explicitly belongs to a different handle."""
    if profile.platform not in {"instagram", "tiktok"} or not profile.handle:
        return False
    evidence_handle = extract_handle(evidence_url, profile.platform)
    return bool(evidence_handle and evidence_handle.lower() != profile.handle.lstrip("@").lower())


def _evidence_author_mismatch_count(
    profiles: list[CreatorProfile],
    evidence_links: dict[str, list[str]],
) -> int:
    return sum(
        _social_evidence_author_mismatch(profile, link)
        for profile in profiles
        for link in evidence_links.get(profile.creator_id, [])
    )


def _profiles_from_rows(rows: list[dict[str, Any]]) -> list[CreatorProfile]:
    return [CreatorProfile.from_dict(row) for row in rows]


def _stable_creator_id(platform: str, row: dict[str, Any]) -> str:
    handle = str(row.get("handle", "")).lstrip("@").strip().lower()
    if handle:
        return f"{platform}_{handle}"
    seed = str(row.get("profile_url") or row.get("name") or row.get("evidence_url") or "candidate")
    return f"{platform}_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:16]}"


def _merge_profile_collections(
    primary: list[CreatorProfile],
    secondary: list[CreatorProfile],
    primary_evidence: dict[str, list[str]],
    secondary_evidence: dict[str, list[str]],
) -> tuple[list[CreatorProfile], dict[str, list[str]]]:
    """Merge sources by platform/handle while retaining canonical evidence links."""
    merged = list(primary)
    evidence = {key: list(value) for key, value in primary_evidence.items()}
    by_key = {
        (profile.platform.casefold(), profile.handle.lstrip("@").casefold()): profile
        for profile in merged
        if profile.handle
    }
    for candidate in secondary:
        key = (candidate.platform.casefold(), candidate.handle.lstrip("@").casefold())
        existing = by_key.get(key)
        if existing is None:
            merged.append(candidate)
            by_key[key] = candidate
            existing = candidate
        else:
            existing.name = candidate.name or existing.name
            existing.followers = (
                candidate.followers if candidate.followers is not None else existing.followers
            )
            existing.total_posts = (
                candidate.total_posts if candidate.total_posts is not None else existing.total_posts
            )
            existing.bio = candidate.bio or existing.bio
            existing.content_categories = list(
                dict.fromkeys([*existing.content_categories, *candidate.content_categories])
            )
            if candidate.kol_eligibility == "excluded" or (
                existing.account_type == "unknown" and candidate.account_type != "unknown"
            ):
                existing.account_type = candidate.account_type
                existing.account_type_confidence = candidate.account_type_confidence
                existing.account_type_reason = candidate.account_type_reason
                existing.kol_eligibility = candidate.kol_eligibility
            existing.confidence = max(existing.confidence, candidate.confidence)
            if candidate.source and candidate.source not in existing.source:
                existing.source = (
                    f"{existing.source}+{candidate.source}" if existing.source else candidate.source
                )
        links = [
            *evidence.get(existing.creator_id, []),
            *secondary_evidence.get(candidate.creator_id, []),
        ]
        evidence[existing.creator_id] = list(dict.fromkeys(link for link in links if link))
    return merged, evidence


def _execute_team_quick_search(
    *,
    platform: str = "instagram",
    market: str = "North America",
    topic: str = DEFAULT_TOPIC,
    max_results: int = 20,
    max_queries: int = 6,
    data_root: Path | str = DEFAULT_DATA_ROOT,
    output_dir: Path | str | None = None,
    simulate: bool = False,
    persist_candidates: bool = True,
    cache_hours: int = 24,
    search_results: list[dict[str, str]] | None = None,
    targeting: TargetingCriteria | dict[str, Any] | None = None,
    use_opencli_instagram: bool = False,
    use_ego_browser_fallback: bool = False,
    search_time_budget_sec: float = DEFAULT_SEARCH_TIME_BUDGET_SEC,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
    _run_store: SearchRunStore,
    _run_id: str,
) -> tuple[TeamQuickSearchResult, dict[str, Any]]:
    """Generate and export a shortlist using free public search or simulation."""
    platform = platform.strip().lower()
    if platform not in {"youtube", "instagram", "tiktok"}:
        raise ValueError("platform must be youtube, instagram or tiktok")
    max_results = max(1, min(int(max_results), 100))
    max_queries = max(1, min(int(max_queries), 12))
    targeting_criteria = (
        targeting if isinstance(targeting, TargetingCriteria) else TargetingCriteria.from_dict(targeting)
    )
    discovery_limit = (
        max_results
        if platform == "youtube"
        else min(100, max(max_results * 3, max_results + 20))
    )
    data_root = Path(data_root)
    output_dir = Path(output_dir) if output_dir else data_root / "reports" / "team_shortlists"
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    search_started_at = time.monotonic()
    search_time_budget_sec = max(0.1, float(search_time_budget_sec))
    search_deadline = search_started_at + search_time_budget_sec
    queries = build_team_search_queries(
        platform,
        market,
        topic,
        max_queries=max_queries,
        targeting=targeting_criteria,
    )
    source_mode = "offline_simulation" if simulate else "free_public_web"
    warnings: list[str] = []
    from_cache = False
    review_rows: list[dict[str, Any]] = []
    excluded_rows: list[dict[str, Any]] = []
    _run_store.update_stage(_run_id, "searching_sources")

    cache_path = data_root / "raw" / "quick_search_cache" / (
        _cache_key(
            platform,
            market,
            topic,
            max_queries,
            max_results,
            targeting_criteria,
            use_opencli_instagram,
            use_ego_browser_fallback,
        )
        + ".json"
    )
    cached = None if simulate or search_results is not None else _read_cache(cache_path, cache_hours)
    if cached is not None:
        rows = cached["rows"][:max_results]
        review_rows = cached.get("review_rows", [])[:max_results]
        excluded_rows = cached.get("excluded_rows", [])
        queries = cached.get("queries", queries)
        source_mode = f"{cached.get('source_mode') or 'free_public_web'}_cache"
        from_cache = True
        profiles = _profiles_from_rows(rows)
        diagnostics = cached.get("diagnostics", {})
    else:
        parser = SkillKOLDiscoverySource()
        if simulate:
            search_results = simulated_search_results(platform, market, topic, max_results)
        if platform == "youtube" and search_results is not None:
            profiles, excluded_profiles, evidence_links = _youtube_profiles_from_results(
                search_results,
                parser=parser,
                market=market,
                source_label="offline_simulation" if simulate else "team_search_results",
                max_results=discovery_limit,
                relevance_terms=expand_topic_terms(topic),
            )
            diagnostics = {
                "status": "ok",
                "input_result_count": len(search_results),
                "candidate_count": len(profiles),
                "excluded_non_kol_count": len(excluded_profiles),
                "query_diagnostics": [],
            }
        elif platform == "youtube":
            profiles, excluded_profiles, evidence_links, diagnostics = _discover_youtube_profiles(
                queries=queries,
                market=market,
                relevance_terms=expand_topic_terms(topic),
                max_results=discovery_limit,
                parser=parser,
                deadline=search_deadline,
                progress_callback=progress_callback,
            )
        else:
            source = LiveWebKOLDiscoverySource(evidence_parser=parser, timeout_sec=5)
            opencli_source: InstagramOpenCLISource | None = None
            opencli_profiles: list[CreatorProfile] = []
            opencli_evidence: dict[str, list[str]] = {}
            opencli_summary: dict[str, Any] = {}
            if (
                platform == "instagram"
                and use_opencli_instagram
                and not simulate
                and search_results is None
            ):
                if InstagramOpenCLISource.is_installed():
                    opencli_budget = min(
                        18.0,
                        max(8.0, search_time_budget_sec * 0.40),
                    )
                    opencli_source = InstagramOpenCLISource(
                        timeout_sec=min(12.0, max(6.0, opencli_budget - 1.0))
                    )
                    opencli_deadline = min(
                        search_deadline,
                        time.monotonic() + opencli_budget,
                    )
                    opencli_profiles, opencli_evidence = opencli_source.discover_profiles(
                        # OpenCLI searches accounts rather than post text. One focused
                        # query preserves enough time for profile validation and the
                        # public-web fallback inside the shared 45-second budget.
                        queries=expand_topic_terms(topic)[:1],
                        market=market,
                        relevance_terms=expand_topic_terms(topic),
                        max_results=min(discovery_limit, 8),
                        deadline=opencli_deadline,
                    )
                    opencli_summary = dict(opencli_source.last_summary)
                    if opencli_summary.get("status") == "error":
                        warnings.append(
                            "OpenCLI Instagram account search was unavailable; public web fallback was used"
                        )
                else:
                    opencli_summary = {
                        "provider": "instagram_agent_reach_opencli",
                        "status": "unavailable",
                        "error_code": "opencli_not_installed",
                    }
                    warnings.append(
                        "OpenCLI Instagram was enabled but is not installed; public web fallback was used"
                    )
            if search_results is not None:
                profiles = source.discover_profiles_from_results(
                    search_results,
                    platform=platform,
                    market=market,
                    source_label="offline_simulation" if simulate else "team_search_results",
                    max_results=discovery_limit,
                    relevance_terms=expand_topic_terms(topic),
                )
                diagnostics = {
                    "status": "ok",
                    "input_result_count": len(search_results),
                    "candidate_count": len(profiles),
                    "excluded_non_kol_count": len(source.last_excluded_profiles),
                    "query_diagnostics": [],
                }
            else:
                remaining_before_public = max(0.1, search_deadline - time.monotonic())
                browser_reserve = (
                    min(20.0, max(6.0, search_time_budget_sec * 0.35))
                    if use_ego_browser_fallback and EgoBrowserKOLDiscoverySource.is_installed()
                    else 0.0
                )
                profiles = source.discover_profiles(
                    platform=platform,
                    market=market,
                    queries=queries,
                    max_results=discovery_limit,
                    relevance_terms=expand_topic_terms(topic),
                    time_budget_sec=max(0.1, remaining_before_public - browser_reserve),
                    progress_callback=progress_callback,
                    parallel_queries=2,
                )
                budget_exhausted = source.last_budget_exhausted
                errors = [
                    row for row in source.last_query_diagnostics if row.get("status") == "error"
                ]
                diagnostics = {
                    "status": (
                        "partial"
                        if (budget_exhausted or errors) and profiles
                        else "error"
                        if budget_exhausted or (errors and not profiles)
                        else "no_results"
                        if not profiles
                        else "ok"
                    ),
                    "candidate_count": len(profiles),
                    "excluded_non_kol_count": len(source.last_excluded_profiles),
                    "query_diagnostics": source.last_query_diagnostics,
                    "time_budget_exhausted": budget_exhausted,
                }
                if budget_exhausted:
                    diagnostics["error"] = "Search time budget exceeded"
                if errors:
                    warnings.append(f"{len(errors)} public search queries failed or timed out")
            evidence_links = source.last_evidence_links
            excluded_profiles = source.last_excluded_profiles
            if opencli_profiles:
                profiles, evidence_links = _merge_profile_collections(
                    profiles,
                    opencli_profiles,
                    evidence_links,
                    opencli_evidence,
                )
                source_mode = "agent_reach_opencli+free_public_web"
            remaining_for_enrichment = search_deadline - time.monotonic()
            if (
                opencli_source is not None
                and profiles
                and remaining_for_enrichment >= 3
            ):
                profiles = opencli_source.enrich_profiles(
                    profiles,
                    relevance_terms=expand_topic_terms(topic),
                    max_profiles=min(discovery_limit, 4),
                    deadline=search_deadline,
                )
                opencli_summary = dict(opencli_source.last_summary)
                enriched_count = int(
                    (opencli_summary.get("profile_enrichment") or {}).get("enriched") or 0
                )
                if enriched_count:
                    source_mode = "agent_reach_opencli+free_public_web"
            if platform == "instagram" and use_opencli_instagram:
                diagnostics["instagram_opencli"] = opencli_summary
                if opencli_summary.get("status") in {"error", "partial", "unavailable"}:
                    diagnostics["status"] = "partial" if profiles else "error"
            browser_threshold = min(discovery_limit, max(5, max_results // 2))
            browser_needed = (
                use_ego_browser_fallback
                and not simulate
                and search_results is None
                and len(profiles) < browser_threshold
            )
            if browser_needed:
                browser_remaining = search_deadline - time.monotonic()
                browser_installed = EgoBrowserKOLDiscoverySource.is_installed()
                if browser_installed and browser_remaining >= 3:
                    browser_source = EgoBrowserKOLDiscoverySource(
                        evidence_parser=parser,
                        timeout_sec=min(20.0, browser_remaining),
                    )
                    browser_queries = build_ego_browser_queries(
                        platform,
                        market,
                        topic,
                        max_queries=min(2, max_queries),
                    )
                    browser_profiles = browser_source.discover_profiles(
                        platform=platform,
                        market=market,
                        queries=browser_queries,
                        max_results=discovery_limit,
                        relevance_terms=ego_browser_relevance_terms(topic),
                        time_budget_sec=browser_remaining,
                        max_queries=2,
                    )
                    diagnostics["ego_browser_queries"] = browser_queries
                    diagnostics["ego_browser"] = browser_source.last_summary
                    diagnostics["ego_browser_query_diagnostics"] = (
                        browser_source.last_query_diagnostics
                    )
                    if browser_profiles:
                        profiles, evidence_links = _merge_profile_collections(
                            profiles,
                            browser_profiles,
                            evidence_links,
                            browser_source.last_evidence_links,
                        )
                        excluded_profiles.extend(browser_source.last_excluded_profiles)
                        source_mode = f"{source_mode}+ego_browser"
                        if diagnostics.get("status") == "error":
                            diagnostics["status"] = "partial"
                    else:
                        browser_status = str(
                            browser_source.last_summary.get("status") or "error"
                        )
                        warnings.append(
                            f"EgoLite browser fallback returned no candidates ({browser_status})"
                        )
                        if not profiles:
                            diagnostics["status"] = "error"
                            diagnostics["error"] = (
                                browser_source.last_summary.get("error")
                                or f"EgoLite browser fallback: {browser_status}"
                            )
                else:
                    diagnostics["ego_browser"] = {
                        "provider": "ego_browser_google",
                        "status": "unavailable" if not browser_installed else "skipped",
                        "error_code": (
                            "ego_browser_not_installed"
                            if not browser_installed
                            else "search_time_budget"
                        ),
                    }
                    warnings.append(
                        "EgoLite browser fallback was unavailable or had no remaining time budget"
                    )
            # OpenCLI profile/feed calls can consume most of the remaining
            # budget. Recalculate before starting the public metadata pass
            # instead of using the stale pre-OpenCLI value.
            remaining_for_enrichment = search_deadline - time.monotonic()
            if (
                platform == "instagram"
                and not simulate
                and search_results is None
                and profiles
                and remaining_for_enrichment >= 3
            ):
                enrichment_limit = min(
                    discovery_limit,
                    8,
                    max(1, int(remaining_for_enrichment // 2)),
                )
                instagram_enricher = InstagramFreeEnrichmentSource(
                    max_profiles=enrichment_limit,
                    request_timeout=max(1.0, min(4.0, remaining_for_enrichment / 2)),
                )
                profiles = instagram_enricher.enrich_profiles_public(profiles)
                diagnostics["instagram_public_metadata"] = instagram_enricher.last_summary
                newly_excluded = [profile for profile in profiles if profile.kol_eligibility == "excluded"]
                if newly_excluded:
                    profiles = [profile for profile in profiles if profile.kol_eligibility != "excluded"]
                    excluded_profiles.extend(newly_excluded)
                diagnostics["instagram_public_metadata"]["newly_excluded_non_kol_count"] = len(
                    newly_excluded
                )
            elif platform == "instagram" and profiles and remaining_for_enrichment < 3:
                diagnostics["instagram_public_metadata"] = {
                    "attempted": 0,
                    "enriched": 0,
                    "skipped": "search_time_budget",
                }
                warnings.append("Instagram profile enrichment skipped because the search time budget was exhausted")
        elapsed_seconds = time.monotonic() - search_started_at
        diagnostics["elapsed_seconds"] = round(elapsed_seconds, 2)
        diagnostics["time_budget_sec"] = search_time_budget_sec
        if elapsed_seconds >= search_time_budget_sec:
            diagnostics["time_budget_exhausted"] = True
            diagnostics["status"] = "partial" if profiles else "error"
            diagnostics.setdefault("error", "Search time budget exceeded")
            warnings.append(
                f"Search stopped at the {search_time_budget_sec:.0f}-second time limit; "
                "available partial results were retained"
            )
        targeting_results = {
            profile.creator_id: evaluate_targeting(profile, targeting_criteria)
            for profile in [*profiles, *excluded_profiles]
        }
        targeting_statuses = Counter(
            result.get("target_match_status", "not_requested")
            for result in targeting_results.values()
        )
        targeting_filtered_count = 0
        if targeting_criteria.is_active():
            status_rank = {
                "matched": 4,
                "partial_match": 3,
                "evidence_insufficient": 2,
                "mismatch": 1,
            }
            profiles.sort(
                key=lambda profile: (
                    status_rank.get(
                        targeting_results.get(profile.creator_id, {}).get("target_match_status", ""),
                        0,
                    ),
                    targeting_results.get(profile.creator_id, {}).get("target_match_score") or -1,
                    targeting_results.get(profile.creator_id, {}).get("target_evidence_coverage") or -1,
                    profile.confidence,
                ),
                reverse=True,
            )
            if targeting_criteria.mode == "evidence_only":
                before = len(profiles)
                profiles = [
                    profile
                    for profile in profiles
                    if targeting_results.get(profile.creator_id, {}).get("target_match_status") == "matched"
                ]
                targeting_filtered_count = before - len(profiles)
        review_profiles = [
            profile
            for profile in profiles
            if profile.account_type != "creator" or profile.kol_eligibility != "eligible"
        ][:max_results]
        profiles = [
            profile
            for profile in profiles
            if profile.account_type == "creator" and profile.kol_eligibility == "eligible"
        ][:max_results]
        diagnostics["targeting"] = {
            "criteria": targeting_criteria.to_dict(),
            "status_breakdown": dict(targeting_statuses),
            "filtered_count": targeting_filtered_count,
        }
        mismatch_count = _evidence_author_mismatch_count(
            [*profiles, *excluded_profiles],
            evidence_links,
        )
        diagnostics["evidence_author_mismatch_filtered_count"] = mismatch_count
        if mismatch_count:
            warnings.append(f"Filtered {mismatch_count} evidence links owned by a different account")
        rows = _shortlist_rows(
            profiles,
            evidence_links,
            source_mode,
            generated_at,
            targeting_results,
        )
        review_rows = _shortlist_rows(
            review_profiles,
            evidence_links,
            source_mode,
            generated_at,
            targeting_results,
        )
        excluded_rows = _shortlist_rows(
            excluded_profiles,
            evidence_links,
            source_mode,
            generated_at,
            targeting_results,
        )
        diagnostics["account_type_breakdown"] = dict(
            Counter(
                row.get("account_type", "unknown")
                for row in [*rows, *review_rows, *excluded_rows]
            )
        )
        diagnostics["confirmed_creator_count"] = len(rows)
        diagnostics["identity_review_count"] = len(review_rows)
        cacheable = (
            not simulate
            and search_results is None
            and bool(rows)
            and str(diagnostics.get("status") or "ok").lower() == "ok"
        )
        if cacheable:
            write_json(
                cache_path,
                {
                    "generated_at": generated_at,
                    "rows": rows,
                    "review_rows": review_rows,
                    "excluded_rows": excluded_rows,
                    "queries": queries,
                    "diagnostics": diagnostics,
                    "source_mode": source_mode,
                },
            )
        elif not simulate and search_results is None:
            diagnostics["cache_write_skipped"] = (
                "no_candidates" if not rows else "source_not_fully_successful"
            )

    _run_store.update_stage(_run_id, "evaluating_candidates")
    if excluded_rows:
        excluded_breakdown = Counter(row.get("account_type", "unknown") for row in excluded_rows)
        summary = ", ".join(f"{key}={value}" for key, value in sorted(excluded_breakdown.items()))
        warnings.append(f"Filtered {len(excluded_rows)} non-KOL accounts ({summary})")
    if review_rows:
        warnings.append(
            f"{len(review_rows)} profile(s) were moved out of the KOL shortlist because "
            "public evidence does not confirm an individual creator"
        )
    if not rows:
        warnings.append(
            "No confirmed creator candidates were found; review unconfirmed profiles or broaden the topic"
        )
        if targeting_criteria.is_active() and targeting_criteria.mode == "evidence_only":
            warnings.append(
                "Evidence-only targeting may have removed candidates with unknown target fields; "
                "switch to Rank all to review them"
            )
    else:
        content_evidence_count = sum(row.get("evidence_type") == "content" for row in rows)
        market_review_count = sum("needs review" in str(row.get("market", "")).lower() for row in rows)
        if content_evidence_count < len(rows):
            warnings.append(
                f"{len(rows) - content_evidence_count}/{len(rows)} candidates have profile-only evidence"
            )
        if market_review_count:
            warnings.append(f"{market_review_count}/{len(rows)} candidate markets require manual verification")
    if simulate:
        warnings.append("Simulation rows are synthetic and were not added to the discovery pool")
    if targeting_criteria.is_active() and rows:
        insufficient = sum(
            row.get("target_match_status") in {"partial_match", "evidence_insufficient"}
            for row in rows
        )
        if insufficient:
            warnings.append(
                f"{insufficient}/{len(rows)} targeted candidates still have unknown profile or audience fields"
            )

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_suffix = uuid.uuid4().hex[:10]
    filename = f"{platform}_{'demo_' if simulate else ''}kol_shortlist_{timestamp}_{run_suffix}"
    csv_path = output_dir / f"{filename}.csv"
    tsv_path = output_dir / f"{filename}.tsv"
    diagnostics_path = output_dir / f"{filename}_diagnostics.json"
    _run_store.update_stage(_run_id, "writing_artifacts")
    _write_table(csv_path, rows, ",", "utf-8-sig")
    _write_table(tsv_path, rows, "\t", "utf-8")
    write_json(
        diagnostics_path,
        {
            "generated_at": generated_at,
            "platform": platform,
            "market": market,
            "topic_terms": parse_topic_terms(topic),
            "source_mode": source_mode,
            "from_cache": from_cache,
            "candidate_count": len(rows),
            "identity_review_count": len(review_rows),
            "review_rows": review_rows,
            "excluded_non_kol_count": len(excluded_rows),
            "excluded_account_type_breakdown": dict(
                Counter(row.get("account_type", "unknown") for row in excluded_rows)
            ),
            "excluded_rows": excluded_rows,
            "queries": queries,
            "warnings": warnings,
            "targeting": targeting_criteria.to_dict(),
            "diagnostics": diagnostics,
        },
    )

    if persist_candidates and not simulate and (rows or review_rows):
        _run_store.update_stage(_run_id, "persisting_candidates")
        store = DataStore(data_root=data_root)
        candidate_rows = []
        for row in [*rows, *review_rows]:
            candidate = dict(row)
            candidate["creator_id"] = _stable_creator_id(platform, row)
            candidate["evidence_links"] = [row["evidence_url"]] if row.get("evidence_url") else []
            candidate_rows.append(candidate)
        store.upsert_discovery_candidates(
            candidate_rows,
            source_file=str(csv_path.relative_to(data_root)) if csv_path.is_relative_to(data_root) else csv_path.name,
            source_query=(
                f"team_quick_search:market={market};topic={topic};"
                f"targeting={targeting_criteria.summary() or 'none'}"
            ),
        )
        write_json(data_root / "raw" / f"{platform}_discovery_candidates.json", candidate_rows)
        write_json(
            data_root / "raw" / f"{platform}_discovery_quality_summary.json",
            summarize_profiles(
                _profiles_from_rows([*rows, *review_rows]),
                platform=platform,
                diagnostics=diagnostics,
            ),
        )

    return TeamQuickSearchResult(
        rows=rows,
        review_rows=review_rows,
        excluded_rows=excluded_rows,
        csv_path=str(csv_path),
        tsv_path=str(tsv_path),
        diagnostics_path=str(diagnostics_path),
        source_mode=source_mode,
        from_cache=from_cache,
        queries=queries,
        warnings=warnings,
        targeting=targeting_criteria.to_dict(),
        run_id=_run_id,
    ), diagnostics


def run_team_quick_search(
    *,
    platform: str = "instagram",
    market: str = "North America",
    topic: str = DEFAULT_TOPIC,
    max_results: int = 20,
    max_queries: int = 6,
    data_root: Path | str = DEFAULT_DATA_ROOT,
    output_dir: Path | str | None = None,
    simulate: bool = False,
    persist_candidates: bool = True,
    cache_hours: int = 24,
    search_results: list[dict[str, str]] | None = None,
    targeting: TargetingCriteria | dict[str, Any] | None = None,
    use_opencli_instagram: bool = False,
    use_ego_browser_fallback: bool = False,
    search_time_budget_sec: float = DEFAULT_SEARCH_TIME_BUDGET_SEC,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> TeamQuickSearchResult:
    """Generate a shortlist and journal the complete manual search lifecycle."""
    root = Path(data_root)
    criteria = (
        targeting if isinstance(targeting, TargetingCriteria) else TargetingCriteria.from_dict(targeting)
    )
    run_store = SearchRunStore(root)
    run = run_store.start_run(
        platform=platform,
        market=market,
        topic_summary=", ".join(parse_topic_terms(topic)),
        targeting_summary=criteria.summary() or "none",
        source_mode=(
            "offline_simulation"
            if simulate
            else "agent_reach_opencli+free_public_web"
            if platform.strip().lower() == "instagram" and use_opencli_instagram
            else "free_public_web+ego_browser_fallback"
            if use_ego_browser_fallback
            else "free_public_web"
        ),
    )
    run_id = str(run["run_id"])

    try:
        result, diagnostics = _execute_team_quick_search(
            platform=platform,
            market=market,
            topic=topic,
            max_results=max_results,
            max_queries=max_queries,
            data_root=root,
            output_dir=output_dir,
            simulate=simulate,
            persist_candidates=persist_candidates,
            cache_hours=cache_hours,
            search_results=search_results,
            targeting=criteria,
            use_opencli_instagram=use_opencli_instagram,
            use_ego_browser_fallback=use_ego_browser_fallback,
            search_time_budget_sec=search_time_budget_sec,
            progress_callback=progress_callback,
            _run_store=run_store,
            _run_id=run_id,
        )
    except Exception as exc:
        run_store.finish_run(
            run_id,
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
        )
        raise

    query_diagnostics = diagnostics.get("query_diagnostics", [])
    query_errors = [row for row in query_diagnostics if row.get("status") == "error"]
    source_status = str(diagnostics.get("status") or "").lower()
    if (
        query_diagnostics
        and len(query_errors) == len(query_diagnostics)
        and not result.rows
        and not result.review_rows
    ) or (
        source_status == "error" and not result.rows and not result.review_rows
    ):
        final_status = "failed"
    elif query_errors or source_status in {"partial", "error"}:
        final_status = "partial"
    else:
        final_status = "success"
    final_error = ""
    if final_status == "failed":
        query_error_messages = [str(row.get("error") or "").strip() for row in query_errors]
        query_error_messages = [message for message in query_error_messages if message]
        final_error = (
            "; ".join(dict.fromkeys(query_error_messages))
            or str(diagnostics.get("error") or "Search source failed")
        )

    run_store.finish_run(
        run_id,
        status=final_status,
        candidate_count=len(result.rows),
        excluded_count=len(result.excluded_rows),
        source_mode=result.source_mode,
        from_cache=result.from_cache,
        source_diagnostics={
            key: value for key, value in diagnostics.items() if key != "query_diagnostics"
        },
        query_diagnostics=query_diagnostics,
        warnings=result.warnings,
        artifact_paths={
            "csv": result.csv_path,
            "tsv": result.tsv_path,
            "diagnostics": result.diagnostics_path,
        },
        candidate_rows=result.rows,
        error=final_error,
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a team-ready KOL shortlist without required APIs")
    parser.add_argument("--platform", choices=["youtube", "instagram", "tiktok"], default="youtube")
    parser.add_argument("--market", default="North America")
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument("--max-results", type=int, default=20)
    parser.add_argument("--max-queries", type=int, default=6)
    parser.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--no-persist", action="store_true")
    parser.add_argument(
        "--instagram-opencli",
        action="store_true",
        help="Use the local OpenCLI/Chrome Instagram session, with public-web fallback",
    )
    parser.add_argument(
        "--ego-browser-fallback",
        action="store_true",
        help="Use EgoLite's real browser only when public discovery returns too few candidates",
    )
    parser.add_argument("--creator-type", action="append", choices=CREATOR_TYPES, default=[])
    parser.add_argument("--creator-age", choices=["18-24", "25-34", "35-44", "45-54", "55+"], default="")
    parser.add_argument("--audience-age", choices=["18-24", "25-34", "35-44", "45-54", "55+"], default="")
    parser.add_argument("--audience-focus", choices=["women", "men", "all_genders"], default="")
    parser.add_argument("--audience-interests", default="")
    parser.add_argument("--content-language", choices=["english", "spanish", "french"], default="")
    parser.add_argument("--follower-min", type=int, default=None)
    parser.add_argument("--follower-max", type=int, default=None)
    parser.add_argument("--targeting-mode", choices=["rank_all", "evidence_only"], default="rank_all")
    parser.add_argument(
        "--search-time-budget",
        type=float,
        default=DEFAULT_SEARCH_TIME_BUDGET_SEC,
        help="Maximum live-search time in seconds before returning partial results",
    )
    args = parser.parse_args(argv)

    result = run_team_quick_search(
        platform=args.platform,
        market=args.market,
        topic=args.topic,
        max_results=args.max_results,
        max_queries=args.max_queries,
        data_root=args.data_root,
        output_dir=args.output_dir,
        simulate=args.simulate,
        persist_candidates=not args.no_persist,
        cache_hours=0 if args.no_cache else 24,
        targeting={
            "creator_types": args.creator_type,
            "creator_age_band": args.creator_age,
            "audience_age_band": args.audience_age,
            "audience_focus": args.audience_focus,
            "audience_interests": args.audience_interests,
            "content_language": args.content_language,
            "follower_min": args.follower_min,
            "follower_max": args.follower_max,
            "mode": args.targeting_mode,
        },
        use_opencli_instagram=args.instagram_opencli,
        use_ego_browser_fallback=args.ego_browser_fallback,
        search_time_budget_sec=args.search_time_budget,
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0 if result.rows else 2


if __name__ == "__main__":
    raise SystemExit(main())

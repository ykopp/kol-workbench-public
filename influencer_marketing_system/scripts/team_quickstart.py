"""Low-cost team entry point for generating a review-ready KOL shortlist."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from influencer_marketing_system.layer1_collection.sources.discovery_quality import summarize_profiles
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import (
    LiveWebKOLDiscoverySource,
    SUPPORTED_PUBLIC_WEB_PLATFORMS,
)
from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import SkillKOLDiscoverySource
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.utils import write_json


DEFAULT_DATA_ROOT = _ROOT / "influencer_marketing_system" / "data"
DEFAULT_TOPIC = "smart bike helmet, urban cycling, e-bike safety"
SHORTLIST_FIELDS = (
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
    "source",
    "discovery_mode",
    "data_status",
    "recommended_action",
    "generated_at",
)


@dataclass
class TeamQuickSearchResult:
    rows: list[dict[str, Any]]
    csv_path: str
    tsv_path: str
    diagnostics_path: str
    source_mode: str
    from_cache: bool
    queries: list[str]
    warnings: list[str]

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


def build_team_search_queries(
    platform: str,
    market: str,
    topic: str,
    max_queries: int = 6,
) -> list[str]:
    """Build only topic and market queries, omitting unrelated default pools."""
    platform = platform.strip().lower()
    domain = SUPPORTED_PUBLIC_WEB_PLATFORMS.get(platform)
    if not domain:
        raise ValueError("platform must be instagram or tiktok")
    terms = parse_topic_terms(topic)
    market_term = (market or "Global").strip()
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
    query_groups = [
        [f'site:{domain} "{term}" {market_query}' for term in terms],
        [f'site:{domain} "{term}" creator' for term in terms],
        [f'site:{domain} "{term}" review' for term in terms],
        [f'site:{domain}/{path} "{term}"' for term in terms],
    ]
    queries = [query for group in query_groups for query in group]
    return queries[: max(1, min(int(max_queries), 12))]


def simulated_search_results(platform: str, market: str, topic: str, count: int) -> list[dict[str, str]]:
    """Create clearly synthetic SERP rows for an offline pipeline test."""
    terms = parse_topic_terms(topic)
    rows: list[dict[str, str]] = []
    for index in range(1, max(1, min(int(count), 30)) + 1):
        handle = f"lumos_demo_not_real_{index:02d}"
        term = terms[(index - 1) % len(terms)]
        if platform == "instagram":
            url = f"https://www.instagram.com/reel/DEMO_NOT_REAL_{index:02d}/"
        else:
            url = f"https://www.tiktok.com/@{handle}/video/900000000000000{index:02d}"
        rows.append(
            {
                "title": f"@{handle} synthetic {term} review",
                "snippet": f"Simulation only. {market} creator evidence for {term}; not a real account.",
                "url": url,
                "query": f"offline simulation: {term}",
            }
        )
    return rows


def _cache_key(platform: str, market: str, topic: str, max_queries: int, max_results: int) -> str:
    payload = json.dumps(
        {
            "platform": platform,
            "market": market,
            "topic": parse_topic_terms(topic),
            "max_queries": max_queries,
            "max_results": max_results,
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
        if not isinstance(payload.get("rows"), list):
            return None
        return payload
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def _write_table(path: Path, rows: list[dict[str, Any]], delimiter: str, encoding: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=SHORTLIST_FIELDS, delimiter=delimiter, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _shortlist_rows(
    profiles: list[CreatorProfile],
    evidence_links: dict[str, list[str]],
    source_mode: str,
    generated_at: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for profile in profiles:
        links = evidence_links.get(profile.creator_id, [])
        evidence_url = links[0] if links else profile.profile_url
        is_content_evidence = (
            "/reel/" in evidence_url
            or "/p/" in evidence_url
            or "/tv/" in evidence_url
            or "/video/" in evidence_url
        )
        evidence_type = "content" if is_content_evidence else "profile_only"
        rows.append(
            {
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
                "source": profile.source,
                "discovery_mode": source_mode,
                "data_status": (
                    "profile_only_needs_content_evidence"
                    if evidence_type == "profile_only"
                    else "metrics_pending" if profile.followers is None else "profile_metrics_available"
                ),
                "recommended_action": "verify_evidence_before_outreach",
                "generated_at": generated_at,
            }
        )
    return rows


def _profiles_from_rows(rows: list[dict[str, Any]]) -> list[CreatorProfile]:
    return [CreatorProfile.from_dict(row) for row in rows]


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
) -> TeamQuickSearchResult:
    """Generate and export a shortlist using free public search or simulation."""
    platform = platform.strip().lower()
    if platform not in {"instagram", "tiktok"}:
        raise ValueError("platform must be instagram or tiktok")
    max_results = max(1, min(int(max_results), 100))
    max_queries = max(1, min(int(max_queries), 12))
    data_root = Path(data_root)
    output_dir = Path(output_dir) if output_dir else data_root / "reports" / "team_shortlists"
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    queries = build_team_search_queries(platform, market, topic, max_queries=max_queries)
    source_mode = "offline_simulation" if simulate else "free_public_web"
    warnings: list[str] = []
    from_cache = False

    cache_path = data_root / "raw" / "quick_search_cache" / (
        _cache_key(platform, market, topic, max_queries, max_results) + ".json"
    )
    cached = None if simulate or search_results is not None else _read_cache(cache_path, cache_hours)
    if cached is not None:
        rows = cached["rows"][:max_results]
        queries = cached.get("queries", queries)
        source_mode = "free_public_web_cache"
        from_cache = True
        profiles = _profiles_from_rows(rows)
        diagnostics = cached.get("diagnostics", {})
    else:
        parser = SkillKOLDiscoverySource()
        source = LiveWebKOLDiscoverySource(evidence_parser=parser, timeout_sec=8)
        if simulate:
            search_results = simulated_search_results(platform, market, topic, max_results)
        if search_results is not None:
            profiles = source.discover_profiles_from_results(
                search_results,
                platform=platform,
                market=market,
                source_label="offline_simulation" if simulate else "team_search_results",
                max_results=max_results,
                relevance_terms=parse_topic_terms(topic),
            )
            diagnostics = {
                "status": "ok",
                "input_result_count": len(search_results),
                "candidate_count": len(profiles),
                "query_diagnostics": [],
            }
        else:
            profiles = source.discover_profiles(
                platform=platform,
                market=market,
                queries=queries,
                max_results=max_results,
                relevance_terms=parse_topic_terms(topic),
            )
            diagnostics = {
                "status": "ok",
                "candidate_count": len(profiles),
                "query_diagnostics": source.last_query_diagnostics,
            }
            errors = [row for row in source.last_query_diagnostics if row.get("status") == "error"]
            if errors:
                warnings.append(f"{len(errors)} public search queries failed or timed out")
        rows = _shortlist_rows(profiles, source.last_evidence_links, source_mode, generated_at)
        if not simulate and search_results is None:
            write_json(
                cache_path,
                {
                    "generated_at": generated_at,
                    "rows": rows,
                    "queries": queries,
                    "diagnostics": diagnostics,
                },
            )

    if not rows:
        warnings.append("No public candidates were found; broaden the topic or retry later")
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

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{platform}_{'demo_' if simulate else ''}kol_shortlist_{timestamp}"
    csv_path = output_dir / f"{filename}.csv"
    tsv_path = output_dir / f"{filename}.tsv"
    diagnostics_path = output_dir / f"{filename}_diagnostics.json"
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
            "queries": queries,
            "warnings": warnings,
            "diagnostics": diagnostics,
        },
    )

    if persist_candidates and not simulate and rows:
        store = DataStore(data_root=data_root)
        candidate_rows = []
        for row in rows:
            candidate = dict(row)
            candidate["creator_id"] = f"{platform}_{row['handle'].lstrip('@').lower()}"
            candidate["evidence_links"] = [row["evidence_url"]] if row.get("evidence_url") else []
            candidate_rows.append(candidate)
        store.upsert_discovery_candidates(
            candidate_rows,
            source_file=str(csv_path.relative_to(data_root)) if csv_path.is_relative_to(data_root) else csv_path.name,
            source_query=f"team_quick_search:market={market};topic={topic}",
        )
        write_json(data_root / "raw" / f"{platform}_discovery_candidates.json", candidate_rows)
        write_json(
            data_root / "raw" / f"{platform}_discovery_quality_summary.json",
            summarize_profiles(profiles, platform=platform, diagnostics=diagnostics),
        )

    return TeamQuickSearchResult(
        rows=rows,
        csv_path=str(csv_path),
        tsv_path=str(tsv_path),
        diagnostics_path=str(diagnostics_path),
        source_mode=source_mode,
        from_cache=from_cache,
        queries=queries,
        warnings=warnings,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a team-ready KOL shortlist without required APIs")
    parser.add_argument("--platform", choices=["instagram", "tiktok"], default="instagram")
    parser.add_argument("--market", default="North America")
    parser.add_argument("--topic", default=DEFAULT_TOPIC)
    parser.add_argument("--max-results", type=int, default=20)
    parser.add_argument("--max-queries", type=int, default=6)
    parser.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--simulate", action="store_true")
    parser.add_argument("--no-cache", action="store_true")
    parser.add_argument("--no-persist", action="store_true")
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
    )
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    return 0 if result.rows else 2


if __name__ == "__main__":
    raise SystemExit(main())

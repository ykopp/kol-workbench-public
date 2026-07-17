"""CLI for KOL candidate discovery from skill artifacts and public search."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import SkillKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import LiveWebKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import build_social_search_queries
from influencer_marketing_system.layer1_collection.sources.discovery_quality import summarize_profiles
from influencer_marketing_system.layer1_collection.sources.firecrawl_kol_discovery import FirecrawlKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import InstagramFreeEnrichmentSource
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.utils import write_json

REQUIRED_SEARCH_RESULT_COLUMNS = {"title", "snippet", "url", "query"}


def _sort_profiles(profiles):
    source_rank = {
        "live_web_search": 3,
        "firecrawl_search": 3,
    }
    return sorted(
        profiles,
        key=lambda p: (
            p.confidence,
            source_rank.get(p.source, 2 if p.source.startswith("search_results_file:") else 1),
            bool(p.profile_url),
            p.name,
        ),
        reverse=True,
    )


def _dedupe_key(profile) -> tuple[str, str]:
    return (
        profile.platform,
        (profile.profile_url or profile.handle or profile.creator_id or profile.name).rstrip("/").lower(),
    )


def _profile_examples(profiles, source: str, limit: int = 12) -> list[dict[str, object]]:
    examples = []
    for profile in profiles[:limit]:
        examples.append(
            {
                "source": source,
                "name": profile.name,
                "handle": profile.handle,
                "profile_url": profile.profile_url,
                "followers": profile.followers,
                "confidence": profile.confidence,
                "market": profile.market,
                "observed_or_inferred": profile.observed_or_inferred,
                "source_note": profile.source,
            }
        )
    return examples


def _merge_profiles(base, incoming):
    seen = {_dedupe_key(p) for p in base}
    added = 0
    for profile in incoming:
        key = _dedupe_key(profile)
        if key in seen:
            continue
        seen.add(key)
        base.append(profile)
        added += 1
    return added


def _write_csv(path: Path, rows: list[dict[str, object]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def load_search_result_rows(path: Path) -> tuple[list[dict[str, str]], str, list[str]]:
    """Load search result CSV/TSV rows and validate the expected columns."""
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        fieldnames = set(reader.fieldnames or [])
        missing = sorted(REQUIRED_SEARCH_RESULT_COLUMNS - fieldnames)
        if missing:
            raise ValueError(
                "search results file missing required columns: "
                f"{', '.join(missing)}; required columns: {', '.join(sorted(REQUIRED_SEARCH_RESULT_COLUMNS))}"
            )
        rows = list(reader)
    return rows, delimiter, sorted(fieldnames)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Discover KOL candidates from prior skill outputs and public search")
    parser.add_argument(
        "--platform",
        default="instagram",
        choices=["instagram", "tiktok"],
        help="Public-web platform to discover",
    )
    parser.add_argument("--market", default="Global", help="Target market label")
    parser.add_argument("--max-results", type=int, default=100)
    parser.add_argument("--data-root", default=None, help="Data root for output files")
    parser.add_argument("--kol-pr-dir", default=None, help="Override KOL_PR artifact directory")
    parser.add_argument("--live-web", action="store_true", help="Also run live public web search")
    parser.add_argument("--firecrawl", action="store_true", help="Also run optional Firecrawl public-web search")
    parser.add_argument(
        "--enrich",
        action="store_true",
        help="Use free Instaloader enrichment for Instagram when available",
    )
    parser.add_argument("--query", action="append", default=[], help="Live search query; can be repeated")
    parser.add_argument(
        "--search-results-file",
        default=None,
        help="CSV/TSV file with title,snippet,url,query columns from any free search source",
    )
    args = parser.parse_args(argv)

    data_store = DataStore(data_root=Path(args.data_root) if args.data_root else None)
    source = SkillKOLDiscoverySource(kol_pr_dir=Path(args.kol_pr_dir) if args.kol_pr_dir else None)
    diagnostics = {
        "generated_at": datetime.now().isoformat(),
        "platform": args.platform.lower(),
        "market": args.market,
        "source_attempts": {},
        "search_queries": [],
        "search_results_files": [],
        "candidate_examples": [],
        "warnings": [],
    }
    profiles = source.discover_profiles(
        platform=args.platform,
        market=args.market,
        max_results=args.max_results,
    )
    diagnostics["source_attempts"]["skill_kol_discovery"] = {
        "status": "ok",
        "candidate_count": len(profiles),
        "max_results": args.max_results,
    }
    diagnostics["candidate_examples"].extend(_profile_examples(profiles, "skill_kol_discovery"))
    if args.live_web:
        live_queries = args.query or build_social_search_queries(
            platform=args.platform,
            market=args.market,
            max_queries=min(max(args.max_results, 1), 50),
        )
        diagnostics["search_queries"] = [
            {"source": "live_web_kol_discovery", "index": idx + 1, "query": query}
            for idx, query in enumerate(live_queries)
        ]
        live_source = LiveWebKOLDiscoverySource(evidence_parser=source)
        live_profiles = live_source.discover_profiles(
            platform=args.platform,
            market=args.market,
            queries=live_queries,
            max_results=args.max_results,
        )
        added = _merge_profiles(profiles, live_profiles)
        diagnostics["source_attempts"]["live_web_kol_discovery"] = {
            "status": "ok",
            "candidate_count": len(live_profiles),
            "added_count": added,
            "query_count": len(live_queries),
            "max_results": args.max_results,
            "queries_with_candidates": sum(
                1 for row in live_source.last_query_diagnostics if row.get("candidate_key_count", 0) > 0
            ),
        }
        diagnostics["query_diagnostics"] = live_source.last_query_diagnostics
        diagnostics["candidate_examples"].extend(_profile_examples(live_profiles, "live_web_kol_discovery"))
        profiles = _sort_profiles(profiles)[: args.max_results]
    if args.firecrawl:
        firecrawl_queries = args.query or build_social_search_queries(
            platform=args.platform,
            market=args.market,
            max_queries=min(max(args.max_results, 1), 50),
        )
        diagnostics["search_queries"].extend(
            {"source": "firecrawl_kol_discovery", "index": idx + 1, "query": query}
            for idx, query in enumerate(firecrawl_queries)
        )
        firecrawl_source = FirecrawlKOLDiscoverySource(evidence_parser=source)
        firecrawl_profiles = firecrawl_source.discover_profiles(
            platform=args.platform,
            market=args.market,
            queries=firecrawl_queries,
            max_results=args.max_results,
        )
        added = _merge_profiles(profiles, firecrawl_profiles)
        diagnostics["source_attempts"]["firecrawl_kol_discovery"] = {
            **firecrawl_source.last_summary,
            "added_count": added,
            "max_results": args.max_results,
        }
        diagnostics.setdefault("query_diagnostics", []).extend(firecrawl_source.last_query_diagnostics)
        diagnostics["candidate_examples"].extend(_profile_examples(firecrawl_profiles, "firecrawl_kol_discovery"))
        if firecrawl_source.last_summary.get("status") == "skipped":
            diagnostics["warnings"].extend(firecrawl_source.last_summary.get("warnings", []))
        profiles = _sort_profiles(profiles)[: args.max_results]
    if args.search_results_file:
        result_path = Path(args.search_results_file)
        rows, delimiter, columns = load_search_result_rows(result_path)
        diagnostics["search_results_files"].append(
            {
                "path": str(result_path),
                "row_count": len(rows),
                "delimiter": "\\t" if delimiter == "\t" else ",",
                "columns": columns,
            }
        )
        file_profiles = LiveWebKOLDiscoverySource(evidence_parser=source).discover_profiles_from_results(
            rows,
            platform=args.platform,
            market=args.market,
            source_label=f"search_results_file:{result_path.name}",
            max_results=args.max_results,
        )
        added = _merge_profiles(profiles, file_profiles)
        diagnostics["source_attempts"][f"search_results_file:{result_path.name}"] = {
            "status": "ok",
            "row_count": len(rows),
            "candidate_count": len(file_profiles),
            "added_count": added,
        }
        diagnostics["candidate_examples"].extend(
            _profile_examples(file_profiles, f"search_results_file:{result_path.name}")
        )
        profiles = _sort_profiles(profiles)[: args.max_results]
    if args.enrich and args.platform == "instagram":
        enricher = InstagramFreeEnrichmentSource(max_profiles=args.max_results)
        profiles = enricher.enrich_profiles(profiles)
        diagnostics["enrichment"] = {"instaloader": enricher.last_summary}
        write_json(data_store.raw / f"{args.platform.lower()}_enrichment_summary.json", enricher.last_summary)
    elif args.enrich:
        diagnostics["warnings"].append("Instaloader enrichment is Instagram-only; TikTok enrichment was skipped.")
    profiles = _sort_profiles(profiles)[: args.max_results]

    out_path = data_store.raw / f"{args.platform.lower()}_kol_discovery_candidates.json"
    quality_path = data_store.raw / f"{args.platform.lower()}_discovery_quality_summary.json"
    diagnostics_path = data_store.raw / f"{args.platform.lower()}_discovery_diagnostics.json"
    examples_csv_path = data_store.raw / f"{args.platform.lower()}_discovery_candidate_examples.csv"
    queries_csv_path = data_store.raw / f"{args.platform.lower()}_discovery_search_queries.csv"
    query_diagnostics_csv_path = data_store.raw / f"{args.platform.lower()}_discovery_query_diagnostics.csv"
    write_json(out_path, [p.to_dict() for p in profiles])
    data_store.upsert_discovery_candidates(
        profiles,
        source_file=str(out_path.relative_to(data_store.root) if out_path.is_relative_to(data_store.root) else out_path),
        source_query="skill_powered_discovery:"
        + ",".join(
            [
                f"platform={args.platform.lower()}",
                f"market={args.market}",
                f"live_web={bool(args.live_web)}",
                f"firecrawl={bool(args.firecrawl)}",
                f"search_results_file={Path(args.search_results_file).name if args.search_results_file else ''}",
            ]
        ),
    )
    write_json(diagnostics_path, diagnostics)
    write_json(quality_path, summarize_profiles(profiles, platform=args.platform.lower(), diagnostics=diagnostics))
    _write_csv(
        examples_csv_path,
        diagnostics["candidate_examples"],
        [
            "source",
            "name",
            "handle",
            "profile_url",
            "followers",
            "confidence",
            "market",
            "observed_or_inferred",
            "source_note",
        ],
    )
    _write_csv(queries_csv_path, diagnostics["search_queries"], ["source", "index", "query"])
    _write_csv(
        query_diagnostics_csv_path,
        diagnostics.get("query_diagnostics", []),
        ["source", "index", "query", "search_result_count", "candidate_key_count", "status", "error"],
    )
    print(f"[KOL Discovery] {len(profiles)} {args.platform} candidates")
    print(f"[KOL Discovery] Output: {out_path}")
    print(f"[KOL Discovery] Quality: {quality_path}")
    print(f"[KOL Discovery] Diagnostics: {diagnostics_path}")
    print(f"[KOL Discovery] Candidate examples CSV: {examples_csv_path}")
    print(f"[KOL Discovery] Search queries CSV: {queries_csv_path}")
    print(f"[KOL Discovery] Query diagnostics CSV: {query_diagnostics_csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

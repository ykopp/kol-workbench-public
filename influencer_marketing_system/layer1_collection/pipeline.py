"""L1 Pipeline: Multi-source data collection and screening orchestrator.

Usage:
    python -m influencer_marketing_system --mode full
    python -m influencer_marketing_system --mode brand
    python -m influencer_marketing_system --mode competitor
    python -m influencer_marketing_system --mode industry
"""


import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Ensure project root is on sys.path
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.utils import write_json
from influencer_marketing_system.layer1_collection.screening.cache import CacheStore
from influencer_marketing_system.layer1_collection.screening.filters import ScreeningEngine, create_default_filter_set
from influencer_marketing_system.layer1_collection.sources.brand_kol import BrandKOLDataSource
from influencer_marketing_system.layer1_collection.sources.competitor_kol import CompetitorKOLDataSource
from influencer_marketing_system.layer1_collection.sources.industry_kol import IndustryKOLDataSource
from influencer_marketing_system.layer1_collection.sources.youtube_source import YouTubeDataSource
from influencer_marketing_system.layer1_collection.sources.instagram_source import InstagramDataSource
from influencer_marketing_system.layer1_collection.sources.discovery_quality import summarize_profiles
from influencer_marketing_system.layer1_collection.sources.firecrawl_kol_discovery import FirecrawlKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import InstagramFreeEnrichmentSource
from influencer_marketing_system.layer1_collection.sources.instagram_session_enrichment import InstagramSessionEnrichmentSource
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import (
    LiveWebKOLDiscoverySource,
    build_instagram_search_queries,
    build_tiktok_search_queries,
)
from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import SkillKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.tiktok_source import TikTokDataSource
from influencer_marketing_system.layer1_collection.sources.reddit_source import RedditDataSource
from influencer_marketing_system.scripts.discover_kol_candidates import load_search_result_rows
from influencer_marketing_system.scripts.import_content_metrics import build_content_metrics


# Project root
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_CONFIG_DIR = _PROJECT_ROOT / "config"

# Default source mapping
_SOURCE_CLASSES = {
    "youtube": YouTubeDataSource,
    "instagram": InstagramDataSource,
    "live_web_kol_discovery": LiveWebKOLDiscoverySource,
    "skill_kol_discovery": SkillKOLDiscoverySource,
    "tiktok": TikTokDataSource,
    "reddit": RedditDataSource,
    "brand_kol": BrandKOLDataSource,
    "competitor_kol": CompetitorKOLDataSource,
    "industry_kol": IndustryKOLDataSource,
}


class L1Pipeline:
    """Orchestrates multi-source data collection, screening, and output."""

    def __init__(
        self,
        data_root: Optional[Path] = None,
        instagram_enrich: bool = False,
        instagram_session_enrich: bool = False,
        instagram_brand_probe: bool = False,
        instagram_firecrawl: bool = False,
        instagram_live_max_queries: int = 12,
        instagram_live_max_results: int = 40,
        instagram_session_max_profiles: int = 5,
        instagram_search_results_file: Optional[Path] = None,
        tiktok_firecrawl: bool = False,
        tiktok_live_max_queries: int = 12,
        tiktok_live_max_results: int = 40,
        tiktok_search_results_file: Optional[Path] = None,
    ):
        if data_root is None:
            data_root = _PROJECT_ROOT / "data"

        self.data_store = DataStore(data_root=data_root)
        self.instagram_enrich = instagram_enrich
        self.instagram_session_enrich = instagram_session_enrich
        self.instagram_brand_probe = instagram_brand_probe
        self.instagram_firecrawl = instagram_firecrawl
        self.instagram_live_max_queries = instagram_live_max_queries
        self.instagram_live_max_results = instagram_live_max_results
        self.instagram_session_max_profiles = instagram_session_max_profiles
        self.instagram_search_results_file = Path(instagram_search_results_file) if instagram_search_results_file else None
        self.tiktok_firecrawl = tiktok_firecrawl
        self.tiktok_live_max_queries = tiktok_live_max_queries
        self.tiktok_live_max_results = tiktok_live_max_results
        self.tiktok_search_results_file = Path(tiktok_search_results_file) if tiktok_search_results_file else None
        self.cache = CacheStore(ttl_hours=24.0)
        self.screening = ScreeningEngine()
        self._profiles: List[CreatorProfile] = []
        self._errors: List[Dict[str, str]] = []

    # ---- Source accessors ----

    @property
    def youtube(self) -> YouTubeDataSource:
        return YouTubeDataSource()

    @property
    def brand_kol(self) -> BrandKOLDataSource:
        return BrandKOLDataSource()

    @property
    def competitor_kol(self) -> CompetitorKOLDataSource:
        return CompetitorKOLDataSource()

    @property
    def industry_kol(self) -> IndustryKOLDataSource:
        return IndustryKOLDataSource()

    @property
    def instagram(self) -> InstagramDataSource:
        return InstagramDataSource()

    @property
    def skill_kol_discovery(self) -> SkillKOLDiscoverySource:
        return SkillKOLDiscoverySource()

    @property
    def live_web_kol_discovery(self) -> LiveWebKOLDiscoverySource:
        return LiveWebKOLDiscoverySource()

    @property
    def firecrawl_kol_discovery(self) -> FirecrawlKOLDiscoverySource:
        return FirecrawlKOLDiscoverySource()

    @property
    def instagram_free_enrichment(self) -> InstagramFreeEnrichmentSource:
        return InstagramFreeEnrichmentSource()

    @property
    def instagram_session_enrichment(self) -> InstagramSessionEnrichmentSource:
        return InstagramSessionEnrichmentSource(max_profiles=self.instagram_session_max_profiles)

    @property
    def tiktok(self) -> TikTokDataSource:
        return TikTokDataSource()

    @property
    def reddit(self) -> RedditDataSource:
        return RedditDataSource()

    # ---- Collection modes ----

    def run_brand_mode(self) -> List[CreatorProfile]:
        """Import existing brand KOL data from KOL_PR/."""
        print("[L1] Running brand mode (import existing KOL_PR data)...")
        try:
            profiles = self.brand_kol.import_all_creators()
            print(f"[L1] Imported {len(profiles)} brand KOL profiles")
            return profiles
        except Exception as e:
            self._errors.append({"source": "brand_kol", "error": str(e)})
            print(f"[L1] Brand import error: {e}")
            return []

    def _preserve_existing_profiles_for_brand_refresh(
        self,
        fresh_profiles: List[CreatorProfile],
        *,
        brand_import_succeeded: bool,
    ) -> List[CreatorProfile]:
        """Keep discovery rows and protect the library when seed files are absent."""
        existing = self.data_store.load_creator_profiles()
        if not existing:
            return fresh_profiles

        fresh_keys = {self._dedupe_key(profile) for profile in fresh_profiles}
        preserved = []
        for profile in existing:
            key = self._dedupe_key(profile)
            if not key or key in fresh_keys:
                continue
            if brand_import_succeeded and str(profile.source).startswith("brand_internal"):
                continue
            preserved.append(profile)

        if not brand_import_succeeded:
            self._errors.append({
                "source": "brand_kol",
                "warning": "No portable KOL_PR seed rows were found; existing creator profiles were preserved.",
            })
        return fresh_profiles + preserved

    def run_competitor_mode(self) -> List[CreatorProfile]:
        """Discover competitor-related KOLs on YouTube."""
        print("[L1] Running competitor mode (reverse prospecting)...")
        profiles = []
        try:
            results = self.competitor_kol.search(max_results=30)
            print(f"[L1] Found {len(results)} competitor KOL search results")

            # Fetch profiles for unique creators
            seen_creators = set()
            for r in results[:15]:  # Limit depth for performance
                creator_url = r.get("creator_url", "")
                if not creator_url or creator_url in seen_creators:
                    continue
                seen_creators.add(creator_url)
                try:
                    profile = self.competitor_kol.fetch_profile(creator_url)
                    if profile and profile.followers:
                        profile.brand_relationship = "competitor_collab"
                        profile.collab_brand_list = [r.get("brand_mentioned", "")]
                        profiles.append(profile)
                except Exception as e:
                    self._errors.append({"source": "competitor", "url": creator_url, "error": str(e)})

            print(f"[L1] Fetched profiles for {len(profiles)} competitor KOLs")
        except Exception as e:
            self._errors.append({"source": "competitor_kol", "error": str(e)})
            print(f"[L1] Competitor mode error: {e}")
        return profiles

    def run_industry_mode(self) -> List[CreatorProfile]:
        """Discover industry-wide KOLs and PR mentions."""
        print("[L1] Running industry mode (broader KOL + PR discovery)...")
        profiles = []
        try:
            results = self.industry_kol.search(max_results=30)
            print(f"[L1] Found {len(results)} industry search results")

            seen_creators = set()
            for r in results[:15]:
                creator_url = r.get("creator_url", "")
                if not creator_url or creator_url in seen_creators:
                    continue
                seen_creators.add(creator_url)
                try:
                    profile = self.industry_kol.fetch_profile(creator_url)
                    if profile and profile.followers:
                        profiles.append(profile)
                except Exception:
                    pass

            print(f"[L1] Fetched profiles for {len(profiles)} industry KOLs")
        except Exception as e:
            self._errors.append({"source": "industry_kol", "error": str(e)})
            print(f"[L1] Industry mode error: {e}")
        return profiles

    def run_full_mode(self) -> List[CreatorProfile]:
        """Run all collection modes and merge results."""
        print("[L1] Running full mode...")
        all_profiles = (
            self.run_brand_mode()
            + self.run_competitor_mode()
            + self.run_industry_mode()
        )

        # Deduplicate by creator_id
        seen_ids = set()
        unique = []
        for p in all_profiles:
            if p.creator_id and p.creator_id not in seen_ids:
                seen_ids.add(p.creator_id)
                unique.append(p)

        print(f"[L1] Full mode complete: {len(unique)} unique profiles")
        return unique

    # ---- Screening & Output ----

    def screen_and_save(
        self,
        profiles: List[CreatorProfile],
        follower_min: Optional[int] = None,
        follower_max: Optional[int] = None,
    ) -> Path:
        """Apply filters, calculate scores, and save to processed data."""
        # Apply default filters
        filters = create_default_filter_set()
        if follower_min is not None:
            filters.add("followers", "gte", follower_min, f"粉丝量≥{follower_min}")
        if follower_max is not None:
            filters.add("followers", "lte", follower_max, f"粉丝量≤{follower_max}")
        filtered = [p for p in profiles if filters.matches(p)]

        # Calculate skill scores
        ranked = self.screening.rank(filtered)

        # Save profiles
        profiles_path = self.data_store.save_creator_profiles(filtered)

        # Save ranking separately
        ranking_path = self.data_store.processed / "creator_ranking.json"
        write_json(ranking_path, ranked)

        # Save collection summary
        summary = {
            "collected_at": datetime.now().isoformat(),
            "total_profiles": len(profiles),
            "filtered_profiles": len(filtered),
            "filters": {
                "follower_min": follower_min,
                "follower_max": follower_max,
            },
            "ranked_top_10": ranked[:10],
            "errors": self._errors,
        }
        write_json(self.data_store.raw / "collection_summary.json", summary)

        print(f"[L1] Saved {len(filtered)} profiles to {profiles_path}")
        print(f"[L1] Ranking saved to {ranking_path}")
        return profiles_path

    def run(
        self,
        mode: str = "full",
        platforms: list = None,
        follower_min: Optional[int] = None,
        follower_max: Optional[int] = None,
    ) -> Path:
        """Run the complete L1 pipeline."""
        if platforms is None:
            platforms = ["youtube"]
        print(f"[L1] Pipeline start - mode: {mode}, platforms: {platforms}")

        profiles = []
        if mode == "brand":
            brand_profiles = self.run_brand_mode()
            profiles = list(brand_profiles)
            profiles += self._run_additional_platforms(platforms, "brand")
            profiles = self._preserve_existing_profiles_for_brand_refresh(
                profiles,
                brand_import_succeeded=bool(brand_profiles),
            )
        elif mode == "competitor":
            profiles = self.run_competitor_mode()
            profiles += self._run_additional_platforms(platforms, "competitor")
        elif mode == "industry":
            profiles = self.run_industry_mode()
            profiles += self._run_additional_platforms(platforms, "industry")
        else:
            profiles = self.run_full_mode()
            profiles += self._run_additional_platforms(platforms, "full")

        # Dedup
        seen_ids = set()
        unique = []
        for p in profiles:
            key = self._dedupe_key(p)
            if key and key not in seen_ids:
                seen_ids.add(key)
                unique.append(p)

        output_path = self.screen_and_save(
            unique,
            follower_min=follower_min,
            follower_max=follower_max,
        )
        try:
            if mode == "brand":
                self.data_store.upsert_historical_library(
                    unique,
                    source_file="L1Pipeline",
                    source_query="brand_import",
                )
                print("[L1] Historical library refreshed from brand import")
            else:
                self.data_store.upsert_discovery_candidates(
                    unique,
                    source_file="L1Pipeline",
                    source_query=f"{mode}_discovery:{','.join(platforms)}",
                )
                print("[L1] Discovery candidate pool refreshed")
        except Exception as e:
            self._errors.append({"source": "kol_library_sync", "error": str(e)})
            print(f"[L1] KOL library sync error: {e}")

        if mode in {"brand", "full"}:
            try:
                summary = build_content_metrics(data_root=self.data_store.root)
                print(
                    "[L1] Content metrics refreshed: "
                    f"{summary.get('content_metric_count', 0)} rows, "
                    f"{summary.get('covered_creator_count', 0)} creators"
                )
            except Exception as e:
                self._errors.append({"source": "content_metrics_import", "error": str(e)})
                print(f"[L1] Content metrics import error: {e}")

        return output_path

    def _run_additional_platforms(self, platforms: list, mode: str) -> list:
        """Run collection on non-YouTube platforms."""
        profiles = []
        for plat in platforms:
            if plat == "youtube":
                continue
            print(f"[L1] Collecting from platform: {plat} ...")
            if plat == "instagram":
                count = 0
                diagnostics = {
                    "source_attempts": {},
                    "enrichment": {},
                    "search_queries": [],
                    "candidate_examples": [],
                    "warnings": [],
                }
                try:
                    skill_profiles = self.skill_kol_discovery.discover_profiles(
                        platform="instagram",
                        market="North America",
                        max_results=100,
                    )
                    profiles.extend(skill_profiles)
                    count += len(skill_profiles)
                    diagnostics["candidate_examples"].extend(
                        self._diagnostic_profile_examples(skill_profiles, "skill_kol_discovery")
                    )
                    diagnostics["source_attempts"]["skill_kol_discovery"] = {
                        "status": "ok",
                        "candidate_count": len(skill_profiles),
                    }
                    print(
                        "[L1]   Instagram skill discovery: "
                        f"{len(skill_profiles)} candidates from KOL_PR artifacts"
                    )
                except Exception as e:
                    self._errors.append({"source": "skill_kol_discovery", "error": str(e)})
                    diagnostics["source_attempts"]["skill_kol_discovery"] = {
                        "status": "error",
                        "error": str(e)[:180],
                    }
                    print(f"[L1]   Instagram skill discovery error: {e}")
                try:
                    live_queries = build_instagram_search_queries(
                        market="North America",
                        max_queries=self.instagram_live_max_queries,
                    )
                    diagnostics["search_queries"] = [
                        {"source": "live_web_kol_discovery", "index": idx + 1, "query": query}
                        for idx, query in enumerate(live_queries)
                    ]
                    live_source = self.live_web_kol_discovery
                    live_profiles = live_source.discover_profiles(
                        platform="instagram",
                        market="North America",
                        queries=live_queries,
                        max_results=self.instagram_live_max_results,
                    )
                    profiles.extend(live_profiles)
                    count += len(live_profiles)
                    diagnostics["candidate_examples"].extend(
                        self._diagnostic_profile_examples(live_profiles, "live_web_kol_discovery")
                    )
                    diagnostics["source_attempts"]["live_web_kol_discovery"] = {
                        "status": "ok",
                        "candidate_count": len(live_profiles),
                        "query_count": len(live_queries),
                        "max_results": self.instagram_live_max_results,
                        "queries_with_candidates": sum(
                            1 for row in live_source.last_query_diagnostics if row.get("candidate_key_count", 0) > 0
                        ),
                    }
                    diagnostics["query_diagnostics"] = live_source.last_query_diagnostics
                    print(
                        "[L1]   Instagram live web discovery: "
                        f"{len(live_profiles)} candidates from public search"
                    )
                except Exception as e:
                    self._errors.append({"source": "live_web_kol_discovery", "error": str(e)})
                    diagnostics["source_attempts"]["live_web_kol_discovery"] = {
                        "status": "error",
                        "error": str(e)[:180],
                    }
                    print(f"[L1]   Instagram live web discovery error: {e}")
                if self.instagram_firecrawl:
                    try:
                        firecrawl_queries = build_instagram_search_queries(
                            market="North America",
                            max_queries=self.instagram_live_max_queries,
                        )
                        diagnostics["search_queries"].extend(
                            {
                                "source": "firecrawl_kol_discovery",
                                "index": idx + 1,
                                "query": query,
                            }
                            for idx, query in enumerate(firecrawl_queries)
                        )
                        firecrawl_source = self.firecrawl_kol_discovery
                        firecrawl_profiles = firecrawl_source.discover_profiles(
                            platform="instagram",
                            market="North America",
                            queries=firecrawl_queries,
                            max_results=self.instagram_live_max_results,
                        )
                        profiles.extend(firecrawl_profiles)
                        count += len(firecrawl_profiles)
                        diagnostics["source_attempts"]["firecrawl_kol_discovery"] = {
                            **firecrawl_source.last_summary,
                            "max_results": self.instagram_live_max_results,
                        }
                        diagnostics.setdefault("query_diagnostics", []).extend(
                            firecrawl_source.last_query_diagnostics
                        )
                        diagnostics["candidate_examples"].extend(
                            self._diagnostic_profile_examples(firecrawl_profiles, "firecrawl_kol_discovery")
                        )
                        if firecrawl_source.last_summary.get("status") == "skipped":
                            diagnostics["warnings"].extend(firecrawl_source.last_summary.get("warnings", []))
                        print(
                            "[L1]   Instagram Firecrawl discovery: "
                            f"{len(firecrawl_profiles)} candidates"
                        )
                    except Exception as e:
                        self._errors.append({"source": "firecrawl_kol_discovery", "error": str(e)})
                        diagnostics["source_attempts"]["firecrawl_kol_discovery"] = {
                            "status": "error",
                            "error": str(e)[:180],
                        }
                        print(f"[L1]   Instagram Firecrawl discovery error: {e}")
                if self.instagram_search_results_file:
                    try:
                        result_path = self.instagram_search_results_file
                        rows, delimiter, columns = load_search_result_rows(result_path)
                        imported_profiles = self.live_web_kol_discovery.discover_profiles_from_results(
                            rows,
                            platform="instagram",
                            market="North America",
                            source_label=f"search_results_file:{result_path.name}",
                            max_results=self.instagram_live_max_results,
                        )
                        profiles.extend(imported_profiles)
                        count += len(imported_profiles)
                        diagnostics.setdefault("search_results_files", []).append(
                            {
                                "path": str(result_path),
                                "row_count": len(rows),
                                "delimiter": "\\t" if delimiter == "\t" else ",",
                                "columns": columns,
                            }
                        )
                        diagnostics["source_attempts"][f"search_results_file:{result_path.name}"] = {
                            "status": "ok",
                            "row_count": len(rows),
                            "candidate_count": len(imported_profiles),
                            "max_results": self.instagram_live_max_results,
                        }
                        diagnostics["candidate_examples"].extend(
                            self._diagnostic_profile_examples(
                                imported_profiles,
                                f"search_results_file:{result_path.name}",
                            )
                        )
                        print(
                            "[L1]   Instagram search-results import: "
                            f"{len(imported_profiles)} candidates from {result_path}"
                        )
                    except Exception as e:
                        self._errors.append({"source": "instagram_search_results_file", "error": str(e)})
                        diagnostics["source_attempts"]["instagram_search_results_file"] = {
                            "status": "error",
                            "path": str(self.instagram_search_results_file),
                            "error": str(e)[:180],
                        }
                        print(f"[L1]   Instagram search-results import error: {e}")
                if self.instagram_brand_probe:
                    try:
                        src = InstagramDataSource()
                        handles = ["lumoshelmet", "unit1gear", "senaoutdoors", "livallhelmets"]
                        for handle in handles:
                            try:
                                p = src.fetch_profile(f"https://www.instagram.com/{handle}/")
                                if p and p.name and p.followers:
                                    print(
                                        f"[L1]   Instagram brand probe: @{handle} → "
                                        f"{p.followers} followers (not added as KOL)"
                                    )
                                elif p and p.name:
                                    print(f"[L1]   Instagram brand probe: @{handle} → name only (API blocked)")
                            except Exception as e:
                                print(f"[L1]   Instagram @{handle}: {e}")
                    except Exception as e:
                        print(f"[L1] Instagram source error: {e}")
                if count == 0:
                    diagnostics["warnings"].append("instagram candidate discovery returned zero results")
                    print("[L1] Instagram: 0 candidates collected")
                    print("[L1] Meta blocks public Instagram scraping. Configure Apify/Meta API for metric enrichment.")
                if self.instagram_enrich:
                    before = len(profiles)
                    enricher = self.instagram_free_enrichment
                    profiles = enricher.enrich_profiles(profiles)
                    summary = enricher.last_summary
                    print(
                        "[L1]   Instagram free enrichment: "
                        f"{summary.get('enriched', 0)}/{summary.get('attempted', 0)} enriched "
                        f"({before} input candidates)"
                    )
                    diagnostics["enrichment"]["instaloader"] = summary
                    if not summary.get("dependency_available"):
                        diagnostics["warnings"].append("instaloader dependency unavailable or failed")
                    write_json(self.data_store.raw / "instagram_enrichment_summary.json", summary)
                if self.instagram_session_enrich:
                    before = len(profiles)
                    session_enricher = self.instagram_session_enrichment
                    profiles = session_enricher.enrich_profiles(profiles)
                    summary = session_enricher.last_summary
                    print(
                        "[L1]   Instagram session enrichment: "
                        f"{summary.get('enriched', 0)}/{summary.get('attempted', 0)} enriched "
                        f"({before} input candidates)"
                    )
                    diagnostics["enrichment"]["playwright_session"] = summary
                    if not summary.get("session_available"):
                        diagnostics["warnings"].append("instagram playwright session login state missing")
                    write_json(self.data_store.raw / "instagram_session_enrichment_summary.json", summary)
                instagram_profiles = [p for p in profiles if p.platform == "instagram"]
                quality_summary = summarize_profiles(
                    instagram_profiles,
                    platform="instagram",
                    diagnostics=diagnostics,
                )
                write_json(
                    self.data_store.raw / "instagram_discovery_candidates.json",
                    [p.to_dict() for p in instagram_profiles],
                )
                write_json(
                    self.data_store.raw / "instagram_discovery_quality_summary.json",
                    quality_summary,
                )
                write_json(self.data_store.raw / "instagram_discovery_diagnostics.json", diagnostics)
                self._write_diagnostic_csv(
                    self.data_store.raw / "instagram_discovery_candidate_examples.csv",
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
                self._write_diagnostic_csv(
                    self.data_store.raw / "instagram_discovery_search_queries.csv",
                    diagnostics["search_queries"],
                    ["source", "index", "query"],
                )
                self._write_diagnostic_csv(
                    self.data_store.raw / "instagram_discovery_query_diagnostics.csv",
                    diagnostics.get("query_diagnostics", []),
                    ["source", "index", "query", "search_result_count", "candidate_key_count", "status", "error"],
                )
            elif plat == "tiktok":
                count = 0
                diagnostics = {
                    "source_attempts": {},
                    "search_queries": [],
                    "candidate_examples": [],
                    "warnings": [
                        "TikTok discovery uses public web indexes, not TikTok's complete internal search index."
                    ],
                }
                try:
                    skill_profiles = self.skill_kol_discovery.discover_profiles(
                        platform="tiktok",
                        market="North America",
                        max_results=100,
                    )
                    profiles.extend(skill_profiles)
                    count += len(skill_profiles)
                    diagnostics["candidate_examples"].extend(
                        self._diagnostic_profile_examples(skill_profiles, "skill_kol_discovery")
                    )
                    diagnostics["source_attempts"]["skill_kol_discovery"] = {
                        "status": "ok",
                        "candidate_count": len(skill_profiles),
                    }
                    print(
                        "[L1]   TikTok skill discovery: "
                        f"{len(skill_profiles)} candidates from portable KOL artifacts"
                    )
                except Exception as e:
                    self._errors.append({"source": "tiktok_skill_kol_discovery", "error": str(e)})
                    diagnostics["source_attempts"]["skill_kol_discovery"] = {
                        "status": "error",
                        "error": str(e)[:180],
                    }
                    print(f"[L1]   TikTok skill discovery error: {e}")

                try:
                    live_queries = build_tiktok_search_queries(
                        market="North America",
                        max_queries=self.tiktok_live_max_queries,
                    )
                    diagnostics["search_queries"] = [
                        {"source": "live_web_kol_discovery", "index": idx + 1, "query": query}
                        for idx, query in enumerate(live_queries)
                    ]
                    live_source = self.live_web_kol_discovery
                    live_profiles = live_source.discover_profiles(
                        platform="tiktok",
                        market="North America",
                        queries=live_queries,
                        max_results=self.tiktok_live_max_results,
                    )
                    profiles.extend(live_profiles)
                    count += len(live_profiles)
                    diagnostics["candidate_examples"].extend(
                        self._diagnostic_profile_examples(live_profiles, "live_web_kol_discovery")
                    )
                    diagnostics["source_attempts"]["live_web_kol_discovery"] = {
                        "status": "ok",
                        "candidate_count": len(live_profiles),
                        "query_count": len(live_queries),
                        "max_results": self.tiktok_live_max_results,
                        "queries_with_candidates": sum(
                            1 for row in live_source.last_query_diagnostics if row.get("candidate_key_count", 0) > 0
                        ),
                    }
                    diagnostics["query_diagnostics"] = live_source.last_query_diagnostics
                    print(
                        "[L1]   TikTok public-web discovery: "
                        f"{len(live_profiles)} candidates"
                    )
                except Exception as e:
                    self._errors.append({"source": "tiktok_live_web_discovery", "error": str(e)})
                    diagnostics["source_attempts"]["live_web_kol_discovery"] = {
                        "status": "error",
                        "error": str(e)[:180],
                    }
                    print(f"[L1]   TikTok public-web discovery error: {e}")

                if self.tiktok_firecrawl:
                    try:
                        firecrawl_queries = build_tiktok_search_queries(
                            market="North America",
                            max_queries=self.tiktok_live_max_queries,
                        )
                        diagnostics["search_queries"].extend(
                            {
                                "source": "firecrawl_kol_discovery",
                                "index": idx + 1,
                                "query": query,
                            }
                            for idx, query in enumerate(firecrawl_queries)
                        )
                        firecrawl_source = self.firecrawl_kol_discovery
                        firecrawl_profiles = firecrawl_source.discover_profiles(
                            platform="tiktok",
                            market="North America",
                            queries=firecrawl_queries,
                            max_results=self.tiktok_live_max_results,
                        )
                        profiles.extend(firecrawl_profiles)
                        count += len(firecrawl_profiles)
                        diagnostics["source_attempts"]["firecrawl_kol_discovery"] = {
                            **firecrawl_source.last_summary,
                            "max_results": self.tiktok_live_max_results,
                        }
                        diagnostics.setdefault("query_diagnostics", []).extend(
                            firecrawl_source.last_query_diagnostics
                        )
                        diagnostics["candidate_examples"].extend(
                            self._diagnostic_profile_examples(firecrawl_profiles, "firecrawl_kol_discovery")
                        )
                        if firecrawl_source.last_summary.get("status") == "skipped":
                            diagnostics["warnings"].extend(firecrawl_source.last_summary.get("warnings", []))
                        print(f"[L1]   TikTok Firecrawl discovery: {len(firecrawl_profiles)} candidates")
                    except Exception as e:
                        self._errors.append({"source": "tiktok_firecrawl_kol_discovery", "error": str(e)})
                        diagnostics["source_attempts"]["firecrawl_kol_discovery"] = {
                            "status": "error",
                            "error": str(e)[:180],
                        }
                        print(f"[L1]   TikTok Firecrawl discovery error: {e}")

                if self.tiktok_search_results_file:
                    try:
                        result_path = self.tiktok_search_results_file
                        rows, delimiter, columns = load_search_result_rows(result_path)
                        imported_profiles = self.live_web_kol_discovery.discover_profiles_from_results(
                            rows,
                            platform="tiktok",
                            market="North America",
                            source_label=f"search_results_file:{result_path.name}",
                            max_results=self.tiktok_live_max_results,
                        )
                        profiles.extend(imported_profiles)
                        count += len(imported_profiles)
                        diagnostics.setdefault("search_results_files", []).append(
                            {
                                "path": str(result_path),
                                "row_count": len(rows),
                                "delimiter": "\\t" if delimiter == "\t" else ",",
                                "columns": columns,
                            }
                        )
                        diagnostics["source_attempts"][f"search_results_file:{result_path.name}"] = {
                            "status": "ok",
                            "row_count": len(rows),
                            "candidate_count": len(imported_profiles),
                            "max_results": self.tiktok_live_max_results,
                        }
                        diagnostics["candidate_examples"].extend(
                            self._diagnostic_profile_examples(
                                imported_profiles,
                                f"search_results_file:{result_path.name}",
                            )
                        )
                        print(
                            "[L1]   TikTok search-results import: "
                            f"{len(imported_profiles)} candidates from {result_path}"
                        )
                    except Exception as e:
                        self._errors.append({"source": "tiktok_search_results_file", "error": str(e)})
                        diagnostics["source_attempts"]["tiktok_search_results_file"] = {
                            "status": "error",
                            "path": str(self.tiktok_search_results_file),
                            "error": str(e)[:180],
                        }
                        print(f"[L1]   TikTok search-results import error: {e}")

                if count == 0:
                    diagnostics["warnings"].append("TikTok public-web discovery returned zero candidates")
                    print("[L1] TikTok: 0 candidates collected from public web indexes")

                tiktok_profiles = [p for p in profiles if p.platform == "tiktok"]
                quality_summary = summarize_profiles(
                    tiktok_profiles,
                    platform="tiktok",
                    diagnostics=diagnostics,
                )
                write_json(
                    self.data_store.raw / "tiktok_discovery_candidates.json",
                    [p.to_dict() for p in tiktok_profiles],
                )
                write_json(
                    self.data_store.raw / "tiktok_discovery_quality_summary.json",
                    quality_summary,
                )
                write_json(self.data_store.raw / "tiktok_discovery_diagnostics.json", diagnostics)
                self._write_diagnostic_csv(
                    self.data_store.raw / "tiktok_discovery_candidate_examples.csv",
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
                self._write_diagnostic_csv(
                    self.data_store.raw / "tiktok_discovery_search_queries.csv",
                    diagnostics["search_queries"],
                    ["source", "index", "query"],
                )
                self._write_diagnostic_csv(
                    self.data_store.raw / "tiktok_discovery_query_diagnostics.csv",
                    diagnostics.get("query_diagnostics", []),
                    ["source", "index", "query", "search_result_count", "candidate_key_count", "status", "error"],
                )
            elif plat == "reddit":
                count = 0
                try:
                    src = RedditDataSource()
                    results = src.search_brand_mentions("Lumos smart helmet", days_back=30, max_results=5)
                    for r in results:
                        profiles.append(CreatorProfile(
                            creator_id=f"reddit_{hash(r.get('url','')) & 0x7FFFFFFF:08x}",
                            name=r.get("title", "Reddit mention")[:50],
                            platform="reddit",
                            profile_url=r.get("url", ""),
                            source="reddit_websearch",
                            confidence=0.6,
                            observed_or_inferred="Inferred",
                        ))
                        count += 1
                except Exception as e:
                    print(f"[L1] Reddit search error: {e}")
                print(f"[L1] Reddit: collected {count} mentions")
        return profiles

    def _diagnostic_profile_examples(
        self,
        profiles: List[CreatorProfile],
        source: str,
        limit: int = 8,
    ) -> list[dict[str, object]]:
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

    def _write_diagnostic_csv(
        self,
        path: Path,
        rows: list[dict[str, object]],
        fieldnames: list[str],
    ) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    def _dedupe_key(self, profile: CreatorProfile) -> str:
        """Deduplicate the same creator across historical and discovery imports."""
        platform = (profile.platform or "").lower()
        if profile.creator_id:
            return f"{platform}:id:{profile.creator_id.lower()}"
        if profile.profile_url:
            return f"{platform}:url:{profile.profile_url.rstrip('/').lower()}"
        if profile.handle:
            return f"{platform}:handle:{profile.handle.strip('@').lower()}"
        return f"{platform}:name:{profile.name.lower()}"


def main():
    parser = argparse.ArgumentParser(description="L1 Data Collection Pipeline")
    parser.add_argument(
        "--mode",
        default="full",
        choices=["brand", "competitor", "industry", "full"],
        help="Collection mode",
    )
    parser.add_argument(
        "--platforms",
        default="youtube",
        help="Comma-separated platforms: youtube,instagram,tiktok,reddit",
    )
    parser.add_argument(
        "--data-root",
        default=None,
        help="Data root directory (default: ./data)",
    )
    parser.add_argument(
        "--follower-min",
        type=int,
        default=None,
        help="Minimum follower count to keep; unknown followers are retained for review",
    )
    parser.add_argument(
        "--follower-max",
        type=int,
        default=None,
        help="Maximum follower count to keep; unknown followers are retained for review",
    )
    parser.add_argument(
        "--instagram-enrich",
        action="store_true",
        help="Use free Instaloader enrichment for Instagram candidates when available",
    )
    parser.add_argument(
        "--instagram-session-enrich",
        action="store_true",
        help="Use a dedicated logged-in Playwright profile for small-batch Instagram enrichment",
    )
    parser.add_argument(
        "--instagram-brand-probe",
        action="store_true",
        help="Probe Lumos/competitor brand Instagram profiles with Playwright; not added as KOL candidates",
    )
    parser.add_argument(
        "--instagram-firecrawl",
        action="store_true",
        help="Use optional Firecrawl search for Instagram public-web candidate discovery",
    )
    parser.add_argument(
        "--instagram-live-max-queries",
        type=int,
        default=12,
        help="Maximum public-search queries for Instagram discovery",
    )
    parser.add_argument(
        "--instagram-live-max-results",
        type=int,
        default=40,
        help="Maximum Instagram live-web candidates to retain",
    )
    parser.add_argument(
        "--instagram-session-max-profiles",
        type=int,
        default=5,
        help="Maximum Instagram profiles to enrich with the logged-in Playwright session",
    )
    parser.add_argument(
        "--instagram-search-results-file",
        default=None,
        help="CSV/TSV with title,snippet,url,query columns to import into Instagram discovery",
    )
    parser.add_argument(
        "--tiktok-firecrawl",
        action="store_true",
        help="Use optional Firecrawl search for TikTok public-web candidate discovery",
    )
    parser.add_argument(
        "--tiktok-live-max-queries",
        type=int,
        default=12,
        help="Maximum public-search queries for TikTok discovery",
    )
    parser.add_argument(
        "--tiktok-live-max-results",
        type=int,
        default=40,
        help="Maximum TikTok public-web candidates to retain",
    )
    parser.add_argument(
        "--tiktok-search-results-file",
        default=None,
        help="CSV/TSV with title,snippet,url,query columns to import into TikTok discovery",
    )
    args = parser.parse_args()

    platforms = [p.strip().lower() for p in args.platforms.split(",") if p.strip()]

    data_root = Path(args.data_root) if args.data_root else None
    pipeline = L1Pipeline(
        data_root=data_root,
        instagram_enrich=args.instagram_enrich,
        instagram_session_enrich=args.instagram_session_enrich,
        instagram_brand_probe=args.instagram_brand_probe,
        instagram_firecrawl=args.instagram_firecrawl,
        instagram_live_max_queries=args.instagram_live_max_queries,
        instagram_live_max_results=args.instagram_live_max_results,
        instagram_session_max_profiles=args.instagram_session_max_profiles,
        instagram_search_results_file=Path(args.instagram_search_results_file) if args.instagram_search_results_file else None,
        tiktok_firecrawl=args.tiktok_firecrawl,
        tiktok_live_max_queries=args.tiktok_live_max_queries,
        tiktok_live_max_results=args.tiktok_live_max_results,
        tiktok_search_results_file=Path(args.tiktok_search_results_file) if args.tiktok_search_results_file else None,
    )
    result_path = pipeline.run(
        mode=args.mode,
        platforms=platforms,
        follower_min=args.follower_min,
        follower_max=args.follower_max,
    )

    print(f"\n[L1] Pipeline complete.")
    print(f"[L1] Output: {result_path}")

    if pipeline._errors:
        print(f"[L1] Errors: {len(pipeline._errors)}")
        for err in pipeline._errors:
            print(f"  - {err['source']}: {err.get('error', err.get('url', ''))}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

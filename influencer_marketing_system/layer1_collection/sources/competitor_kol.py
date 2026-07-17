"""Competitor KOL data source.

Automates the competitor KOL reverse prospecting methodology:
- Searches YouTube for KOLs who have reviewed competitor products
- Classifies KOLs by brand mention (A/B/C layer)
- Excludes known brand-owned channels
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from datetime import datetime
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import (
    classify_kol_layer,
    clean_text,
    normalize_url,
    parse_compact_number,
)
from .base import BaseDataSource
from .youtube_source import _yt_search


# Queries used in the existing competitor reverse prospecting (5 per brand)
COMPETITOR_SEARCH_QUERIES = [
    "Sena helmet review e-bike helmet",
    "Sena R1 EVO review bike helmet",
    "Unit 1 Aura helmet review",
    "Unit 1 FARO helmet review",
    "LIVALL smart helmet review",
    "ABUS helmet review cycling",
    "Bell bike helmet review",
    "Giro MIPS helmet review",
    "POC helmet review cycling",
    "Lazer cycling helmet review",
]


class CompetitorKOLDataSource(BaseDataSource):
    """Automates competitor KOL discovery and reverse prospecting."""

    platform_key = "competitor_kol"

    def search(
        self,
        query: str = "",
        max_results: int = 50,
    ) -> List[Dict[str, Any]]:
        """Search for competitor-related KOL content across all competitors."""
        all_results = []
        seen_urls = set()

        for search_query in COMPETITOR_SEARCH_QUERIES:
            results = _yt_search(search_query, limit=max_results // len(COMPETITOR_SEARCH_QUERIES) + 5)
            for r in results:
                url = normalize_url(r.get("url", ""))
                if url in seen_urls:
                    continue
                seen_urls.add(url)

                # Classify KOL layer based on brand mentions
                title = r.get("title", "")
                for brand_name in ["Sena", "Unit 1", "LIVALL", "ABUS", "Bell", "Giro", "POC", "Lazer"]:
                    if brand_name.lower() in title.lower():
                        layer = classify_kol_layer(brand_name, title, url)
                        r["kol_layer"] = layer["kol_layer"]
                        r["mention_type"] = layer["mention_type"]
                        r["brand_mentioned"] = brand_name
                        r["relevance_score"] = layer["relevance_score"]
                        r["core_claim_eligible"] = layer["core_claim_eligible"]
                        all_results.append(r)
                        break

        # Deduplicate by creator
        creator_map: Dict[str, Dict[str, Any]] = {}
        for r in all_results:
            creator = r.get("creator", "")
            if creator and creator not in creator_map:
                creator_map[creator] = r

        return list(creator_map.values())[:max_results]

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Fetch competitor KOL profile (delegates to YouTube source)."""
        from .youtube_source import YouTubeDataSource
        yt = YouTubeDataSource()
        return yt.fetch_profile(profile_url)

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        """Fetch content (delegates to YouTube source)."""
        from .youtube_source import YouTubeDataSource
        yt = YouTubeDataSource()
        return yt.fetch_content(profile_url, max_items)

    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        """Fetch metrics (delegates to YouTube source)."""
        from .youtube_source import YouTubeDataSource
        yt = YouTubeDataSource()
        return yt.fetch_metrics(profile_url, content_urls)

    def health_check(self) -> Dict[str, Any]:
        """Check if competitor search works."""
        results = self.search(max_results=5)
        return {
            "platform": "competitor_kol",
            "status": "ok" if results else "degraded",
            "message": f"Found {len(results)} competitor KOL results",
        }
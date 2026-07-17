"""Brand historical KOL data source.

Imports existing KOL/KOC data from the KOL_PR/ directory as the initial
creator profile seed data for the system.
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import (
    calc_engagement_rate,
    classify_content_type,
    clean_text,
    normalize_url,
    parse_compact_number,
    read_json,
    read_tsv,
)
from .base import BaseDataSource


# Path to existing KOL_PR data directory (relative to project root)
_KOL_PR_DIR = Path(__file__).resolve().parents[3] / "KOL_PR"

_PROFILE_URL_OVERRIDES = {
    # YouTube handles can be renamed or removed while the channel ID remains stable.
    # Keep known historical KOL rows usable without trusting a stale vanity handle.
    "https://www.youtube.com/@arleighgreenwald": "https://www.youtube.com/channel/UCoga_NxydHxLWszipSWfJsA",
}

_NOT_FOUND_MARKERS = {
    "not found",
    "not_found",
    "404",
}


class BrandKOLDataSource(BaseDataSource):
    """Import existing brand-internal KOL/KOC data from KOL_PR/ directory."""

    platform_key = "brand_internal"

    def search(
        self,
        query: str = "",
        max_results: int = 100,
    ) -> List[Dict[str, Any]]:
        """Not applicable - brand data is loaded via import, not search."""
        return self._import_all_profiles()

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Not applicable - use import instead."""
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        """Not applicable for brand data source."""
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        """Not applicable for brand data source."""
        return []

    def import_all_creators(self) -> List[CreatorProfile]:
        """Import all KOL data from KOL_PR/ directory."""
        profiles = []

        # Priority 1: Integrated metrics TSV (most complete data)
        metrics_path = _KOL_PR_DIR / "lumos_kol_koc_integrated_metrics_2026-05-12.tsv"
        if metrics_path.exists():
            profiles.extend(self._parse_integrated_metrics(metrics_path))

        # Priority 2: Master v2 TSV
        master_path = _KOL_PR_DIR / "lumos_kol_koc_master_v2_2026-05-12.tsv"
        if master_path.exists():
            profiles.extend(self._parse_master_v2(master_path))

        # Priority 3: Shortlist TSV
        shortlist_path = _KOL_PR_DIR / "lumos_kol_koc_shortlist_2026-05-12.tsv"
        if shortlist_path.exists():
            # Only import those not already covered
            existing_ids = {p.creator_id for p in profiles}
            from_shortlist = self._parse_shortlist(shortlist_path)
            profiles.extend([p for p in from_shortlist if p.creator_id not in existing_ids])

        return profiles

    def _import_all_profiles(self) -> List[Dict[str, Any]]:
        """Internal: return all profiles as dicts (for search interface)."""
        return [p.to_dict() for p in self.import_all_creators()]

    # ---- Parsers ----

    def _platforms_from_label(self, platform_str: str) -> List[str]:
        """Expand combined labels such as YT+IG into separate platform rows."""
        value = (platform_str or "").lower()
        platforms = []
        if "youtube" in value or "yt" in value:
            platforms.append("youtube")
        if "instagram" in value or "ig" in value:
            platforms.append("instagram")
        if "tiktok" in value or "tt" in value:
            platforms.append("tiktok")
        return platforms or ["other"]

    def _parse_integrated_metrics(self, path: Path) -> List[CreatorProfile]:
        """Parse the integrated metrics TSV (24 creators with actual data)."""
        rows = read_tsv(path)
        profiles = []
        for row in rows:
            name = row.get("创作者名称", "")
            profile_url = row.get("Profile URL", "")
            platform_str = row.get("平台", "YouTube")
            followers_str = row.get("粉丝量/订阅量", "Unknown")
            avg_views_str = row.get("平均播放量", "Unknown")
            verification = row.get("验证状态", "")

            if self._is_not_found_record(verification, row.get("风险标记", "")):
                continue

            followers = parse_compact_number(followers_str) if followers_str != "Unknown" else None
            avg_views = parse_compact_number(avg_views_str) if avg_views_str != "Unknown" else None
            platforms = self._platforms_from_label(platform_str)

            # Extract content categories from recent video types
            types_str = row.get("视频/内容类型", "")
            categories = [c.strip() for c in types_str.split("|") if c.strip() and c.strip() != "Unknown"]

            # Determine brand relationship
            risk = row.get("风险标记", "")
            is_collab = "已有合作" in risk or "已做过" in risk
            relationship = "existing" if is_collab else "none"
            profile_url = self._canonical_profile_url(profile_url)

            for platform in platforms:
                profiles.append(CreatorProfile(
                    creator_id=f"{platform}_{clean_text(name).replace(' ', '_').lower()}",
                    name=name,
                    handle="",
                    platform=platform,
                    profile_url=normalize_url(profile_url),
                    followers=followers,
                    market=row.get("市场", ""),
                    content_categories=categories,
                    is_brand_collab=is_collab,
                    brand_relationship=relationship,
                    collab_brand_list=["Lumos"] if is_collab else [],
                    collected_at=datetime.now().isoformat(),
                    source="brand_internal_integrated_metrics",
                    confidence=0.90 if "Verified" in verification else 0.70,
                    observed_or_inferred="Observed" if "Verified" in verification else "Inferred",
                ))
        return profiles

    def _canonical_profile_url(self, profile_url: str) -> str:
        """Return a corrected profile URL for known stale historical handles."""
        normalized = normalize_url(profile_url)
        return _PROFILE_URL_OVERRIDES.get(normalized, normalized)

    def _is_not_found_record(self, *values: str) -> bool:
        """Return True when historical QA already marked a profile as unusable."""
        text = " ".join(str(v or "") for v in values).lower()
        return any(marker in text for marker in _NOT_FOUND_MARKERS)

    def _parse_master_v2(self, path: Path) -> List[CreatorProfile]:
        """Parse the master v2 TSV."""
        rows = read_tsv(path)
        profiles = []
        for row in rows:
            creator_name = row.get("Creator", "")
            platform_str = row.get("Platform", "YouTube")
            followers_str = row.get("Followers", "")
            avg_views_str = row.get("AvgViews", "")

            followers = parse_compact_number(followers_str) if followers_str else None
            platforms = self._platforms_from_label(platform_str)

            er_str = (row.get("エンゲージメント率", "") or row.get("エンゲージメント率", "") or "").replace("%", "")
            try:
                engagement_rate = float(er_str) if er_str else None
            except ValueError:
                engagement_rate = None

            for platform in platforms:
                profiles.append(CreatorProfile(
                    creator_id=f"{platform}_{clean_text(creator_name).replace(' ', '_').lower()}",
                    name=creator_name,
                    handle="",
                    platform=platform,
                    followers=followers,
                    collected_at=datetime.now().isoformat(),
                    source="brand_internal_master_v2",
                    confidence=0.75,
                    observed_or_inferred="Observed",
                ))
        return profiles

    def _parse_shortlist(self, path: Path) -> List[CreatorProfile]:
        """Parse the shortlist TSV."""
        rows = read_tsv(path)
        profiles = []
        for row in rows:
            name = row.get("账号/创作者名称", "")
            platform_str = row.get("平台", "YouTube")
            profile_url = row.get("Profile URL", "")
            market = row.get("市场", "")
            priority = row.get("优先级", "")

            if self._is_not_found_record(
                row.get("验证状态", ""),
                row.get("风险标记", ""),
                row.get("备注", ""),
                row.get("Recommended Action", ""),
            ):
                continue

            platforms = self._platforms_from_label(platform_str)
            profile_url = self._canonical_profile_url(profile_url)

            for platform in platforms:
                profiles.append(CreatorProfile(
                    creator_id=f"{platform}_{clean_text(name).replace(' ', '_').lower()}",
                    name=name,
                    platform=platform,
                    profile_url=normalize_url(profile_url),
                    market=market,
                    collected_at=datetime.now().isoformat(),
                    source="brand_internal_shortlist",
                    confidence=0.70,
                    observed_or_inferred="Observed",
                ))
        return profiles

"""Base class for all data source adapters in Layer 1.

Each data source (YouTube, Instagram, TikTok, etc.) implements this interface.
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import BrandConfig, ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import load_yaml_config


class BaseDataSource(ABC):
    """Abstract base for platform-specific data sources.

    Subclasses implement the four core methods:
    - search(): Find creators matching search terms
    - fetch_profile(): Get creator profile metadata
    - fetch_content(): Get recent content items
    - fetch_metrics(): Get performance metrics for content
    """

    def __init__(self, config_path: Optional[str] = None):
        self.brands: List[BrandConfig] = []
        self.platform_key: str = ""

    def load_brands(self, config_path: str) -> List[BrandConfig]:
        """Load brand configurations from YAML."""
        from pathlib import Path
        data = load_yaml_config(Path(config_path))
        brands = []
        for b in data.get("brands", []):
            brands.append(BrandConfig(
                entity_id=b.get("entity_id", ""),
                brand=b.get("brand", ""),
                role=b.get("role", ""),
                competitor_type=b.get("competitor_type", ""),
                primary_region=b.get("primary_region", "Global"),
                notes=b.get("notes", ""),
                website=b.get("website", ""),
                youtube=b.get("youtube", ""),
                tiktok=b.get("tiktok", ""),
                instagram=b.get("instagram", ""),
                keywords=b.get("keywords", []),
                competitor_brands=b.get("competitor_brands", []),
            ))
        return brands

    @abstractmethod
    def search(
        self,
        query: str,
        max_results: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search for creators/content matching a query.

        Args:
            query: Search query string.
            max_results: Maximum number of results.

        Returns:
            List of search result dicts with keys: title, url, creator, platform.
        """
        ...

    @abstractmethod
    def fetch_profile(
        self,
        profile_url: str,
    ) -> CreatorProfile:
        """Fetch creator profile metadata.

        Args:
            profile_url: URL of the creator's profile/channel.

        Returns:
            Populated CreatorProfile.
        """
        ...

    @abstractmethod
    def fetch_content(
        self,
        profile_url: str,
        max_items: int = 10,
    ) -> List[ContentMetric]:
        """Fetch recent content items for a creator.

        Args:
            profile_url: URL of the creator's profile/channel.
            max_items: Maximum number of content items.

        Returns:
            List of ContentMetric objects.
        """
        ...

    @abstractmethod
    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        """Fetch detailed metrics for specific content items.

        Args:
            profile_url: URL of the creator's profile/channel.
            content_urls: List of specific content URLs.

        Returns:
            List of ContentMetric objects with populated metrics.
        """
        ...

    def health_check(self) -> Dict[str, Any]:
        """Check if the data source is accessible."""
        return {
            "platform": self.platform_key,
            "status": "unknown",
            "message": "Not implemented",
        }
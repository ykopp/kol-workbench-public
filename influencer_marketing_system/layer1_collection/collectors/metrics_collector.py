"""Profile metrics collector for Layer 1.

Aggregates metrics collection from various data sources into a unified interface.
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from typing import List, Optional

from influencer_marketing_system.layer1_collection.sources.base import BaseDataSource
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile


class ProfileCollector:
    """Collects creator profile information from a data source."""

    def collect(self, source: BaseDataSource, profile_url: str) -> CreatorProfile:
        return source.fetch_profile(profile_url)


class ContentCollector:
    """Collects content items for a creator from a data source."""

    def collect(
        self,
        source: BaseDataSource,
        profile_url: str,
        max_items: int = 10,
    ) -> List[ContentMetric]:
        return source.fetch_content(profile_url, max_items)


class MetricsCollector:
    """Collects performance metrics for specific content items."""

    def collect(
        self,
        source: BaseDataSource,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        return source.fetch_metrics(profile_url, content_urls)


class ConversionCollector:
    """Collects conversion-related metrics (placeholder for future integration).

    This collector is reserved for future integration with affiliate platforms,
    promo code tracking, and e-commerce attribution data.
    """

    def collect(
        self,
        source: BaseDataSource,
        profile_url: str,
    ) -> dict:
        """Placeholder: return empty conversion data."""
        return {
            "creator_url": profile_url,
            "affiliate_clicks": None,
            "promo_code_usage": None,
            "estimated_conversions": None,
            "conversion_value_usd": None,
            "data_source": "not_implemented",
            "notes": "Conversion metrics require affiliate/promo code integration",
        }
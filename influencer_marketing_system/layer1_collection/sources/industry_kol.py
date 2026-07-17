"""Industry-wide KOL & PR content data source.

Covers:
- Google News RSS for PR mentions across the cycling helmet industry
- Cross-category KOL discovery (tech, lifestyle, urban mobility)
- Generic keyword-based YouTube search for broader industry coverage
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


import email.utils
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import requests

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import (
    classify_kol_layer,
    clean_text,
    normalize_url,
)
from .base import BaseDataSource
from .youtube_source import _yt_search


# Industry search terms
INDUSTRY_SEARCH_QUERIES = [
    "smart bike helmet review 2026",
    "best e-bike helmet",
    "bike commuting safety gear",
    "urban cycling gear review",
    "helmet tech innovation cycling",
    "city bike accessories review",
    "commuter helmet LED signal",
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
    )
}


class IndustryKOLDataSource(BaseDataSource):
    """Industry-wide KOL and PR content data source."""

    platform_key = "industry"

    def __init__(self, config_path: str = ""):
        super().__init__()
        if config_path:
            self.config = __import__("yaml").safe_load(__import__("pathlib").Path(config_path).read_text(encoding="utf-8"))

    def search(
        self,
        query: str = "",
        max_results: int = 50,
    ) -> List[Dict[str, Any]]:
        """Search across industry channels."""
        results = []
        seen_urls = set()

        # YouTube industry search
        for search_query in INDUSTRY_SEARCH_QUERIES[:4]:
            yt_results = _yt_search(search_query, limit=10)
            for r in yt_results:
                url = normalize_url(r.get("url", ""))
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                r["query_category"] = "industry_kol"
                results.append(r)

        # Google News RSS for PR mentions
        pr_results = _fetch_industry_pr_rss()
        for r in pr_results:
            url = normalize_url(r.get("url", ""))
            if url in seen_urls:
                continue
            seen_urls.add(url)
            results.append(r)

        return results[:max_results]

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Fetch profile (delegates to YouTube source)."""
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

    def fetch_pr_mentions(
        self,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch industry PR mentions via Google News RSS."""
        if start_date is None:
            start_date = date.today() - timedelta(days=30)
        if end_date is None:
            end_date = date.today()

        return _fetch_industry_pr_rss(start_date, end_date)

    def health_check(self) -> Dict[str, Any]:
        """Check industry source accessibility."""
        try:
            pr = _fetch_industry_pr_rss()
            return {
                "platform": "industry",
                "status": "ok",
                "message": f"Found {len(pr)} industry PR mentions",
            }
        except Exception as e:
            return {"platform": "industry", "status": "error", "message": str(e)}


def _fetch_industry_pr_rss(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Fetch cycling helmet industry PR articles via Google News RSS."""
    if start_date is None:
        start_date = date.today() - timedelta(days=30)
    if end_date is None:
        end_date = date.today()

    queries = [
        'smart bike helmet review',
        'cycling helmet innovation',
        'e-bike helmet safety',
    ]

    results = []
    for q in queries:
        rss_query = f'{q} after:{start_date.isoformat()} before:{(end_date + timedelta(days=1)).isoformat()}'
        url = (
            "https://news.google.com/rss/search?q="
            + urllib.parse.quote_plus(rss_query)
            + "&hl=en-US&gl=US&ceid=US:en"
        )

        try:
            r = requests.get(url, timeout=15, headers=HEADERS)
            if r.status_code != 200:
                continue

            root = ET.fromstring(r.text)
            for item in root.findall(".//item"):
                title = (item.findtext("title") or "").strip()
                link = (item.findtext("link") or "").strip()
                pub = (item.findtext("pubDate") or "").strip()

                try:
                    pub_date = email.utils.parsedate_to_datetime(pub).date()
                except Exception:
                    continue

                results.append({
                    "source": "google_news_rss",
                    "query_category": "industry_pr",
                    "query": q,
                    "title": title,
                    "url": link,
                    "published_date": pub_date.isoformat(),
                    "platform": "news",
                    "type": "pr_mention",
                })
        except Exception:
            continue

    return results
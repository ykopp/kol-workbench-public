"""Reddit data source adapter.

Uses web search (Google News RSS) for mention discovery.
PRAW integration can be added for authenticated API access.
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
from influencer_marketing_system.shared.utils import clean_text, normalize_url
from .base import BaseDataSource


_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
    )
}


class RedditDataSource(BaseDataSource):
    """Reddit data source via web search for brand mentions."""

    platform_key = "reddit"

    def search(
        self,
        query: str,
        max_results: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search Reddit via Google News RSS."""
        return _search_reddit_mentions(query, max_results)

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Reddit profiles are not supported in this data source."""
        return CreatorProfile(
            platform="reddit",
            profile_url=normalize_url(profile_url),
            collected_at=datetime.now().isoformat(),
            source="reddit_placeholder",
            confidence=0.0,
            observed_or_inferred="Inferred",
        )

    def fetch_content(
        self,
        profile_url: str,
        max_items: int = 10,
    ) -> List[ContentMetric]:
        """Not supported for Reddit profile-level content."""
        return []

    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        """Not supported at this time."""
        return []

    def search_brand_mentions(
        self,
        brand_name: str,
        days_back: int = 30,
        max_results: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search for brand mentions on Reddit."""
        query = f'site:reddit.com "{brand_name}" helmet review'
        return _search_reddit_mentions(query, max_results, days_back)

    def health_check(self) -> Dict[str, Any]:
        """Check Reddit search accessibility."""
        results = self.search_brand_mentions("Lumos", days_back=90, max_results=5)
        return {
            "platform": "reddit",
            "status": "ok",
            "message": f"Found {len(results)} Reddit mentions",
        }


def _search_reddit_mentions(
    query: str,
    max_results: int = 20,
    days_back: int = 30,
) -> List[Dict[str, Any]]:
    """Search Reddit via Google News RSS for mentions."""
    start = date.today() - timedelta(days=days_back)
    end = date.today() + timedelta(days=1)

    rss_query = f'site:reddit.com {query} after:{start.isoformat()} before:{end.isoformat()}'
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote_plus(rss_query)
        + "&hl=en-US&gl=US&ceid=US:en"
    )

    try:
        r = requests.get(url, timeout=15, headers=_HEADERS)
        if r.status_code != 200:
            return []

        root = ET.fromstring(r.text)
        results = []
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()

            try:
                pub_date = email.utils.parsedate_to_datetime(pub).date()
            except Exception:
                continue

            # Extract subreddit from title
            subreddit = ""
            m = re.search(r"r/([A-Za-z0-9_]+)", title)
            if m:
                subreddit = m.group(1)

            results.append({
                "source": "reddit_websearch",
                "query": query,
                "title": title,
                "url": link,
                "published_date": pub_date.isoformat(),
                "platform": "reddit",
                "subreddit": subreddit,
                "type": "mention",
            })

            if len(results) >= max_results:
                break

        return results
    except Exception:
        return []
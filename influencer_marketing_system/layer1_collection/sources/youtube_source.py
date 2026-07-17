"""YouTube data source adapter.

Integrates yt-dlp for keyword search discovery and Scrapling DynamicFetcher
for detailed profile and content metrics collection.
"""


import json
import re
import subprocess
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import (
    classify_content_type,
    clean_text,
    normalize_url,
    parse_compact_number,
    parse_subscriber_count,
    parse_video_count,
    youtube_videos_url,
)
from influencer_marketing_system.layer1_collection.screening.cache import CacheStore
from influencer_marketing_system.layer1_collection.sources.base import BaseDataSource


class YouTubeDataSource(BaseDataSource):
    """YouTube data source using yt-dlp search and Scrapling metrics."""

    platform_key = "youtube"

    def __init__(self, config_path: str = "", cache_ttl_hours: float = 24.0):
        super().__init__()
        if config_path:
            self.brands = self.load_brands(config_path)
        self.cache = CacheStore(ttl_hours=cache_ttl_hours)

    def search(
        self,
        query: str,
        max_results: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search YouTube using yt-dlp flat playlist mode."""
        return _yt_search(query, limit=max_results)

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Fetch creator profile using Scrapling DynamicFetcher."""
        cached = self.cache.get(f"profile:{profile_url}")
        if cached:
            return CreatorProfile.from_dict(cached)

        try:
            from scrapling.fetchers import DynamicFetcher
            response = DynamicFetcher.fetch(
                youtube_videos_url(profile_url),
                headless=True,
                timeout=35000,
                wait_until="domcontentloaded",
            )
            text = response.get_all_text() or ""
            subscribers = parse_subscriber_count(text)
            video_count = parse_video_count(text)

            # Extract handle from profile URL
            handle = ""
            m = re.search(r"/@([A-Za-z0-9._-]+)", profile_url)
            if m:
                handle = m.group(1)

            profile = CreatorProfile(
                creator_id=f"yt_{handle}",
                name=handle,
                handle=f"@{handle}",
                platform="youtube",
                profile_url=normalize_url(profile_url),
                followers=_parse_subscribers_int(subscribers),
                total_posts=_parse_videos_int(video_count),
                collected_at=datetime.now().isoformat(),
                source="scrapling_dynamic",
                confidence=0.85,
                observed_or_inferred="Observed",
            )
            self.cache.set(f"profile:{profile_url}", profile.to_dict())
            return profile
        except Exception:
            # Fallback: return minimal profile
            handle = ""
            m = re.search(r"/@([A-Za-z0-9._-]+)", profile_url)
            if m:
                handle = m.group(1)
            return CreatorProfile(
                creator_id=f"yt_{handle}",
                name=handle,
                handle=f"@{handle}" if handle else "",
                platform="youtube",
                profile_url=normalize_url(profile_url),
                collected_at=datetime.now().isoformat(),
                source="fallback",
                confidence=0.3,
                observed_or_inferred="Inferred",
            )

    def fetch_content(
        self,
        profile_url: str,
        max_items: int = 5,
    ) -> List[ContentMetric]:
        """Fetch recent content from a YouTube channel."""
        return _fetch_youtube_videos(profile_url, max_items)

    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        """Fetch detailed metrics for specific YouTube videos."""
        return _fetch_youtube_videos(profile_url, len(content_urls))

    def health_check(self) -> Dict[str, Any]:
        """Check if YouTube is accessible."""
        try:
            results = _yt_search("helmet review", limit=3)
            return {
                "platform": "youtube",
                "status": "ok" if results else "degraded",
                "message": f"Found {len(results)} results for test query",
            }
        except Exception as e:
            return {
                "platform": "youtube",
                "status": "error",
                "message": str(e),
            }


# ---- Private helpers ----

def _yt_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Run yt-dlp flat search."""
    template = "%(title)s\t%(webpage_url)s\t%(channel)s\t%(channel_url)s"
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--flat-playlist", "--print", template,
        f"ytsearch{limit}:{query}",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        results = []
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) >= 4:
                results.append({
                    "source": "youtube_yt_dlp",
                    "query": query,
                    "title": parts[0],
                    "url": parts[1],
                    "creator": parts[2],
                    "creator_url": parts[3],
                    "platform": "youtube",
                })
        return results[:limit]
    except Exception:
        return []


def _parse_subscribers_int(text: str) -> Optional[int]:
    """Parse subscriber text to integer."""
    for pattern in [
        r"([\d.,]+\s*(?:万|千)?位订阅者)",
        r"([\d.,]+\s*[KMB] subscribers)",
        r"([\d.,]+) subscribers",
        r"([\d.,]+)\s*subscribers",
    ]:
        m = re.search(pattern, text)
        if m:
            val = m.group(1)
            result = parse_compact_number(val)
            if result is not None:
                return result
    return None


def _parse_videos_int(text: str) -> Optional[int]:
    """Parse video count text to integer."""
    for pattern in [
        r"([\d,]+\s*个视频)",
        r"([\d,]+)\s*videos",
    ]:
        m = re.search(pattern, text)
        if m:
            result = parse_compact_number(m.group(1))
            if result is not None:
                return result
    return None


def _fetch_youtube_videos(profile_url: str, max_items: int = 5) -> List[ContentMetric]:
    """Fetch recent video data from a YouTube channel using Scrapling."""
    try:
        from scrapling.fetchers import DynamicFetcher
        from urllib.parse import urljoin

        resp = DynamicFetcher.fetch(
            youtube_videos_url(profile_url),
            headless=True,
            timeout=35000,
            wait_until="domcontentloaded",
        )
        text = resp.get_all_text() or ""

        # Build title-to-URL map
        title_urls: Dict[str, str] = {}
        for anchor in resp.css("a"):
            href = anchor.attrib.get("href") or ""
            if "/watch?v=" not in href:
                continue
            label = clean_text(anchor.get_all_text())
            if label and "/watch?v=" in href:
                title_urls[label] = urljoin(
                    "https://www.youtube.com",
                    href.split("&", 1)[0],
                )

        # Parse video entries
        lines = [clean_text(line) for line in text.splitlines()]
        lines = [l for l in lines if l]

        metrics = []
        seen_titles = set()
        for i, line in enumerate(lines):
            if not re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", line):
                continue  # Skip non-duration lines
            if i + 1 >= len(lines):
                continue
            title = lines[i + 1]
            if not title or title in seen_titles or re.fullmatch(r"\d{1,2}:\d{2}(:\d{2})?", title):
                continue

            # Find views and published date in subsequent lines
            window = lines[i + 2:i + 9]
            views_line = next(
                (w for w in window if "次观看" in w.lower() or "views" in w.lower()),
                "Unknown",
            )
            views_raw = re.sub(r"(次观看|views).*", "", views_line, flags=re.I).strip()
            views = parse_compact_number(views_raw)

            published = next(
                (w for w in window if any(
                    m in w.lower()
                    for m in ("前", "ago", "天前", "周前", "个月前", "hours ago", "days ago", "weeks ago")
                )),
                "Unknown",
            )

            content_type = classify_content_type(title)
            content_url = title_urls.get(title, "Unknown")

            metrics.append(ContentMetric(
                content_id=f"yt_{hash(content_url) & 0x7FFFFFFF:08x}",
                creator_id="",
                title=title,
                url=content_url,
                platform="youtube",
                content_type=content_type,
                published_at=_parse_published(published),
                views=views,
                likes=None,
                comments=None,
                shares=None,
                engagement_rate=None,
                collected_at=datetime.now().isoformat(),
                confidence=0.80,
            ))
            seen_titles.add(title)
            if len(metrics) >= max_items:
                break

        return metrics
    except Exception:
        return []


def _parse_published(text: str) -> str:
    """Convert relative time to approximate ISO date."""
    if not text or text == "Unknown":
        return ""
    today = date.today()
    text_lower = text.lower()

    import re as _re
    # Days
    m = _re.search(r"(\d+)\s*(天前|days ago|d ago)", text_lower)
    if m:
        d = today - __import__("datetime").timedelta(days=int(m.group(1)))
        return d.isoformat()
    # Weeks
    m = _re.search(r"(\d+)\s*(周前|weeks ago|w ago)", text_lower)
    if m:
        d = today - __import__("datetime").timedelta(weeks=int(m.group(1)))
        return d.isoformat()
    # Months
    m = _re.search(r"(\d+)\s*(个月前|months ago|mo ago)", text_lower)
    if m:
        d = today - __import__("datetime").timedelta(days=int(m.group(1)) * 30)
        return d.isoformat()
    # Years
    m = _re.search(r"(\d+)\s*(年前|years ago|y ago)", text_lower)
    if m:
        d = today - __import__("datetime").timedelta(days=int(m.group(1)) * 365)
        return d.isoformat()

    return today.isoformat()

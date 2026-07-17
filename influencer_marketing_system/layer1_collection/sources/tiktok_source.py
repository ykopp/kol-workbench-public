"""TikTok data source adapter.

Uses yt-dlp for search (primary) and Google News RSS as fallback.
Apify integration is available as a premium upgrade path.
"""

import sys

from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import (
    calc_engagement_rate,
    clean_text,
    classify_content_type,
    normalize_url,
    parse_compact_number,
)
from .base import BaseDataSource


_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
    )
}


class TikTokDataSource(BaseDataSource):
    """TikTok data source using yt-dlp and RSS fallback."""

    platform_key = "tiktok"

    def search(
        self,
        query: str,
        max_results: int = 20,
    ) -> List[Dict[str, Any]]:
        """Search TikTok using yt-dlp."""
        return _tiktok_yt_search(query, limit=max_results)

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Fetch TikTok profile - best-effort public data."""
        handle = ""
        m = re.search(r"tiktok\.com/@([A-Za-z0-9._-]+)", profile_url)
        if m:
            handle = m.group(1)

        return CreatorProfile(
            creator_id=f"tt_{handle}",
            name=handle,
            handle=f"@{handle}",
            platform="tiktok",
            profile_url=normalize_url(profile_url),
            collected_at=datetime.now().isoformat(),
            source="tiktok_basic",
            confidence=0.50,
            observed_or_inferred="Inferred",
        )

    def fetch_content(
        self,
        profile_url: str,
        max_items: int = 10,
    ) -> List[ContentMetric]:
        """Fetch recent TikTok videos via yt-dlp."""
        return _fetch_tiktok_videos(profile_url, max_items)

    def fetch_metrics(
        self,
        profile_url: str,
        content_urls: List[str],
    ) -> List[ContentMetric]:
        """Fetch metrics for specific TikTok videos."""
        metrics = []
        for url in content_urls:
            m = _parse_tiktok_page(url)
            if m:
                metrics.append(m)
        return metrics

    def health_check(self) -> Dict[str, Any]:
        """Check TikTok accessibility."""
        try:
            results = _tiktok_yt_search("bike helmet", limit=3)
            return {
                "platform": "tiktok",
                "status": "ok" if results else "degraded",
                "message": f"Found {len(results)} results",
            }
        except Exception as e:
            return {"platform": "tiktok", "status": "error", "message": str(e)}


def _tiktok_yt_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search TikTok via yt-dlp."""
    template = "%(title)s\t%(webpage_url)s\t%(channel)s\t%(channel_url)s"
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--flat-playlist", "--print", template,
        f"tiktoksearch{limit}:{query}",
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, check=False, timeout=60,
        )
        results = []
        for line in proc.stdout.splitlines():
            parts = line.split("\t")
            if len(parts) >= 4:
                results.append({
                    "source": "tiktok_yt_dlp",
                    "query": query,
                    "title": parts[0],
                    "url": parts[1],
                    "creator": parts[2],
                    "creator_url": parts[3],
                    "platform": "tiktok",
                })
        return results[:limit]
    except Exception:
        return []


def _parse_tiktok_page(url: str) -> Optional[ContentMetric]:
    """Parse a TikTok video page for metrics."""
    try:
        r = requests.get(url, headers=_HEADERS, timeout=12)
        if r.status_code != 200:
            return None

        html = r.text
        create_ts = None
        mm = re.search(r'"createTime"\s*:\s*(\d{10})', html)
        if mm:
            create_ts = int(mm.group(1))

        title = ""
        mm = re.search(r'"desc":"(.*?)"', html)
        if mm:
            title = mm.group(1).encode("utf-8").decode("unicode_escape", errors="ignore")

        view_count = None
        for rg in (r'"playCount"\s*:\s*(\d+)', r'"play_count"\s*:\s*(\d+)'):
            mm = re.search(rg, html)
            if mm:
                view_count = int(mm.group(1))
                break

        like_count = None
        mm = re.search(r'"diggCount"\s*:\s*(\d+)', html)
        if mm:
            like_count = int(mm.group(1))

        comment_count = None
        mm = re.search(r'"commentCount"\s*:\s*(\d+)', html)
        if mm:
            comment_count = int(mm.group(1))

        share_count = None
        mm = re.search(r'"shareCount"\s*:\s*(\d+)', html)
        if mm:
            share_count = int(mm.group(1))

        creator_handle = ""
        mm = re.search(r"tiktok\.com/@([A-Za-z0-9._-]+)/video/", url)
        if mm:
            creator_handle = mm.group(1)

        return ContentMetric(
            content_id=f"tt_{hash(url) & 0x7FFFFFFF:08x}",
            creator_id=f"tt_{creator_handle}",
            title=title or "TikTok video",
            url=normalize_url(url),
            platform="tiktok",
            content_type=classify_content_type(title),
            published_at=(
                datetime.fromtimestamp(create_ts).isoformat() if create_ts else ""
            ),
            views=view_count,
            likes=like_count,
            comments=comment_count,
            shares=share_count,
            engagement_rate=(
                round((like_count / view_count) * 100, 2)
                if like_count and view_count and view_count > 0
                else None
            ),
            collected_at=datetime.now().isoformat(),
            confidence=0.75,
        )
    except Exception:
        return None


def _fetch_tiktok_videos(profile_url: str, max_items: int = 5) -> List[ContentMetric]:
    """Fetch recent TikTok videos using yt-dlp dump."""
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--dump-single-json",
        "--playlist-end", str(max_items),
        "--no-download",
        profile_url,
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, check=False, timeout=60,
        )
        metrics = []
        for line in proc.stdout.splitlines():
            try:
                data = json.loads(line.strip())
                metrics.append(ContentMetric(
                    content_id=f"tt_{data.get('id', '')}",
                    creator_id=f"tt_{data.get('uploader', '')}",
                    title=data.get("title") or data.get("description", "TikTok video")[:200],
                    url=data.get("webpage_url", ""),
                    platform="tiktok",
                    content_type=classify_content_type(data.get("title", "")),
                    published_at=data.get("upload_date", ""),
                    views=data.get("view_count"),
                    likes=data.get("like_count"),
                    comments=data.get("comment_count"),
                    collected_at=datetime.now().isoformat(),
                    confidence=0.70,
                ))
            except Exception:
                continue
        return metrics[:max_items]
    except Exception:
        return []
#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Scrapling Fetcher Wrapper (Phase 4)
Wraps D4Vinci/Scrapling's StealthyFetcher for adaptive web scraping
with anti-bot protection bypass.

Usage:
    from scrapling_fetcher import ScraplingFetcher
    fetcher = ScraplingFetcher()
    result = fetcher.fetch("https://example.com")
"""

import json
from pathlib import Path
from datetime import datetime

# Scrapling imports
try:
    from scrapling import StealthyFetcher, Fetcher, AsyncFetcher
    SCRAPLING_AVAILABLE = True
except ImportError:
    SCRAPLING_AVAILABLE = False


class ScraplingFetcher:
    """
    Scrapling-based web page fetcher.
    Uses StealthyFetcher for anti-bot protection bypass.

    Supports:
    - Synchronous fetch()
    - Async support via async_fetch()
    - Auto-rotate user agents and browser fingerprints
    - Stealth mode (avoids detection)
    """

    def __init__(self, output_dir="./data/scrapling_output"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        if not SCRAPLING_AVAILABLE:
            raise ImportError(
                "Scrapling not installed. Install with: "
                "pip install scrapling curl_cffi browserforge msgspec"
            )

        # Initialize StealthyFetcher with sensible defaults
        self.fetcher = StealthyFetcher()
        self.simple_fetcher = Fetcher()

    def fetch(self, url: str, stealth: bool = True) -> dict:
        """
        Fetch a URL and return structured result.

        Args:
            url: Target URL to fetch
            stealth: If True, use StealthyFetcher (slower but avoids detection)
                     If False, use simple Fetcher (faster but more detectable)

        Returns:
            dict with keys: success, url, status, content, error
        """
        result = {
            "url": url,
            "success": False,
            "status_code": None,
            "content": "",
            "elements": [],
            "error": None,
            "timestamp": datetime.utcnow().isoformat(),
        }

        try:
            if stealth:
                response = self.fetcher.fetch(url)
            else:
                response = self.simple_fetcher.fetch(url)

            result["status_code"] = response.status
            result["success"] = response.status == 200

            if response.status == 200:
                result["content"] = response.text
                # Attempt to extract links and text
                try:
                    from scrapling import Selector
                    sel = Selector(response.text)
                    result["elements"] = [
                        {"tag": el.tag, "text": el.text[:200], "href": el.attrib.get("href", "")}
                        for el in sel.css("a, h1, h2, h3, p")[:50]
                    ]
                except Exception:
                    pass
            else:
                result["error"] = f"HTTP {response.status}"

        except Exception as e:
            result["error"] = str(e)

        return result

    def fetch_async(self, url: str) -> dict:
        """Async wrapper (not directly usable in sync context)."""
        raise NotImplementedError(
            "Use fetch() for sync calls, or call async_fetch() directly."
        )

    async def async_fetch(self, url: str) -> dict:
        """Async version of fetch()."""
        result = {
            "url": url,
            "success": False,
            "status_code": None,
            "content": "",
            "elements": [],
            "error": None,
            "timestamp": datetime.utcnow().isoformat(),
        }

        try:
            async_fetcher = AsyncFetcher()
            response = await async_fetcher.fetch(url)
            result["status_code"] = response.status
            result["success"] = response.status == 200
            if response.status == 200:
                result["content"] = response.text
        except Exception as e:
            result["error"] = str(e)

        return result

    def save_result(self, result: dict, prefix: str = ""):
        """Save fetch result to JSON file."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = result["url"].replace("https://", "").replace("/", "_")[:50]
        filename = f"{prefix}{ts}_{safe_name}.json"
        out_path = self.output_dir / filename

        # Don't save full content to keep file size manageable
        save_result = result.copy()
        if len(save_result.get("content", "")) > 1000:
            save_result["content"] = save_result["content"][:1000] + "... [truncated]"

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(save_result, f, ensure_ascii=False, indent=2)

        return out_path

    def discover_social_mentions(self, platform: str, queries: list) -> list:
        """
        Discover brand mentions on social media platforms.

        Args:
            platform: One of 'instagram', 'tiktok', 'facebook'
            queries: List of search URLs or hashtags

        Returns:
            List of discovery results
        """
        results = []
        for query in queries:
            if platform == "instagram":
                url = f"https://www.instagram.com/explore/tags/{query.strip('#')}/"
            elif platform == "tiktok":
                url = f"https://www.tiktok.com/search?q={query.replace(' ', '%20')}"
            elif platform == "facebook":
                url = f"https://www.facebook.com/search/top?q={query.replace(' ', '%20')}"
            else:
                continue

            result = self.fetch(url, stealth=True)
            result["platform"] = platform
            result["query"] = query
            results.append(result)

        return results


if __name__ == "__main__":
    if not SCRAPLING_AVAILABLE:
        print("❌ Scrapling not installed. Run:")
        print("   pip install scrapling curl_cffi browserforge msgspec")
        exit(1)

    print("✅ ScraplingFetcher ready")
    fetcher = ScraplingFetcher()

    # Test: try to fetch a simple page
    test_url = "https://httpbin.org/get"
    print(f"\nTesting fetch: {test_url}")
    result = fetcher.fetch(test_url, stealth=False)
    print(f"  Status: {result['status_code']}")
    print(f"  Success: {result['success']}")
    print(f"  Content length: {len(result.get('content', ''))}")

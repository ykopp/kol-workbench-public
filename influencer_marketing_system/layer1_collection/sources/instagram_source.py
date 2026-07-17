"""Instagram data source using Playwright persistent login state.

WORKFLOW:
  1. Run this once with headless=False to login manually:
     python instagram_source.py --login
  2. Subsequent runs use saved browser state (cookies/localStorage)
  3. Extract profile data from embedded JSON in page source

No credentials are stored — browser state is saved to ~/.ig_browser_state/
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import classify_content_type, parse_compact_number
from influencer_marketing_system.layer1_collection.sources.base import BaseDataSource

_IG_BROWSER_STATE = Path.home() / ".ig_browser_state"
_IG_USER_DATA_DIR = Path.home() / ".ig_browser_state" / "user_data"


class InstagramDataSource(BaseDataSource):
    """Instagram data source using Playwright persistent login."""

    platform_key = "instagram"

    def __init__(self, config_path: str = "", user_data_dir: Optional[Path] = None, headless: bool = False):
        super().__init__()
        self.user_data_dir = Path(user_data_dir) if user_data_dir else _IG_USER_DATA_DIR
        self.headless = headless
        self._browser = None
        self._context = None
        self._page = None
        self._pw = None

    def search(self, query: str, max_results: int = 20) -> List[Dict[str, Any]]:
        """Instagram search not supported without login. Returns empty."""
        return []

    def _ensure_browser(self) -> bool:
        """Launch Playwright with persistent context. Returns True if logged in."""
        if self._page is not None:
            return True
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("[IG] playwright not installed. Run: pip install playwright && playwright install chromium")
            return False

        self.user_data_dir.parent.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self._context = self._pw.chromium.launch_persistent_context(
            user_data_dir=str(self.user_data_dir),
            headless=self.headless,
            viewport={"width": 390, "height": 844},
            device_scale_factor=3,
            is_mobile=True,
            has_touch=True,
            user_agent=(
                "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                "AppleWebKit/605.1.15 (KHTML, like Gecko) "
                "Version/17.0 Mobile/15E148 Safari/604.1"
            ),
            locale="zh-CN",
        )
        self._page = self._context.new_page()
        return True

    def _close_browser(self):
        if self._context:
            try:
                self._context.close()
            except Exception:
                pass
            self._context = None
            self._page = None
        if self._pw:
            try:
                self._pw.stop()
            except Exception:
                pass
            self._pw = None

    def login_interactive(self, wait_seconds: int = 180):
        """Open non-headless browser for manual login."""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            print("playwright not installed")
            return False

        self.user_data_dir.parent.mkdir(parents=True, exist_ok=True)
        print("[IG] 正在打开浏览器...")
        pw = sync_playwright().start()
        context = pw.chromium.launch_persistent_context(
            user_data_dir=str(self.user_data_dir),
            headless=False,
            viewport={"width": 390, "height": 844},
            device_scale_factor=3,
            is_mobile=True,
            has_touch=True,
        )
        page = context.new_page()
        page.goto("https://www.instagram.com/accounts/login/", wait_until="domcontentloaded")
        print("[IG] 浏览器已打开，请在浏览器中登录 Instagram")
        print(f"[IG] 等待登录完成 (最多 {wait_seconds} 秒)...")

        # Wait for login by checking URL changes away from login page
        import time
        for i in range(wait_seconds):
            time.sleep(1)
            try:
                url = page.evaluate("window.location.href")
                if "/accounts/login/" not in url and "/challenge/" not in url:
                    print(f"[IG] 检测到登录成功! (当前 URL: {url})")
                    time.sleep(1)  # Let cookies settle
                    break
            except Exception:
                pass
        else:
            print("[IG] 超时 - 将使用当前浏览器状态")

        context.close()
        pw.stop()
        print(f"[IG] 登录状态已保存到 {self.user_data_dir}")
        return True

    def _extract_profile_from_page(self, handle: str, timeout_ms: int = 20000) -> Optional[Dict[str, Any]]:
        """Extract profile data from Instagram page visible text."""
        try:
            self._page.goto(
                f"https://www.instagram.com/{handle}/",
                wait_until="networkidle",
                timeout=timeout_ms,
            )
            self._page.wait_for_timeout(2000)

            if "login" in self._page.url.lower() or "accounts" in self._page.url.lower():
                return None

            # Extract from visible text (most reliable across Instagram updates)
            body = self._page.inner_text("body")

            # Parse followers: "1,234 followers" or "1.2K followers" or "1 粉丝"
            followers = None
            for m in re.finditer(r'([\d,KMkm.]+)\s*(followers?|粉丝)', body, re.I):
                followers = parse_compact_number(m.group(1))
                if followers:
                    break

            # Parse posts: "567 posts" or "567 帖子"
            posts = None
            for m in re.finditer(r'([\d,KMkm.]+)\s*(posts?|帖子)', body, re.I):
                posts = parse_compact_number(m.group(1))
                if posts:
                    break

            # Parse following: "789 following" or "789 关注"
            following = None
            for m in re.finditer(r'([\d,KMkm.]+)\s*(following|关注)', body, re.I):
                following = parse_compact_number(m.group(1))
                if following:
                    break

            # Parse full name (first line that isn't the handle)
            full_name = handle
            skip_words = {'登录', '注册', 'Instagram', '关注', '发消息', 'Following', 'Message', 'Follow', '展开', '更多', '打开应用', 'Open App', '返回', 'Back', '', handle}
            lines = [l.strip() for l in body.split('\n') if l.strip() and l.strip() not in skip_words]
            for line in lines[:8]:
                # Skip lines that look like stats, URLs, or UI elements
                if re.match(r'^[\d,KMkm.]+', line):
                    continue
                if len(line) >= 2 and not line.startswith('@') and not line.startswith('#'):
                    # Skip lines that are clearly not names
                    if any(w in line for w in ['粉丝', 'followers', '帖子', 'posts', '关注', 'following', '应用', 'App']):
                        continue
                    full_name = line
                    break

            # Parse bio (text after name until stats)
            bio = ""
            bio_started = False
            for line in lines:
                if bio_started:
                    if re.match(r'^[\d,KMkm.]+\s', line):
                        break
                    if line and line not in ('关注', '发消息', 'Following', 'Message', 'Follow'):
                        bio += line + ' '
                if line == full_name:
                    bio_started = True

            if followers is not None or posts is not None:
                return {
                    "handle": handle,
                    "full_name": full_name,
                    "followers": followers,
                    "bio": bio.strip()[:300],
                    "posts": posts or 0,
                    "following": following,
                }

            return None
        except Exception as e:
            print(f"[IG] Error extracting profile for @{handle}: {e}")
            return None

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        """Fetch Instagram profile using Playwright persistent session."""
        handle = _extract_handle(profile_url)
        if not handle:
            return CreatorProfile(platform="instagram")

        if not self._ensure_browser():
            return CreatorProfile(
                creator_id=f"ig_{handle}",
                name=handle,
                platform="instagram",
                profile_url=profile_url,
                source="instagram_no_playwright",
                confidence=0.1,
                observed_or_inferred="Inferred",
            )

        try:
            data = self._extract_profile_from_page(handle)
        finally:
            self._close_browser()

        if not data:
            return CreatorProfile(
                creator_id=f"ig_{handle}",
                name=handle,
                handle=f"@{handle}",
                platform="instagram",
                profile_url=profile_url,
                collected_at=datetime.now().isoformat(),
                source="instagram_blocked",
                confidence=0.15,
                observed_or_inferred="Inferred",
            )

        return CreatorProfile(
            creator_id=f"ig_{handle}",
            name=data["full_name"] or handle,
            handle=f"@{handle}",
            platform="instagram",
            profile_url=f"https://www.instagram.com/{handle}/",
            followers=data["followers"],
            bio=data.get("bio", "")[:300],
            collected_at=datetime.now().isoformat(),
            source="instagram_playwright",
            confidence=0.75 if data["followers"] else 0.3,
            observed_or_inferred="Observed" if data["followers"] else "Inferred",
        )

    def fetch_profile_keep_open(self, profile_url: str, timeout_ms: int = 10000) -> CreatorProfile:
        """Fetch a profile while keeping the browser open for batch enrichment."""
        handle = _extract_handle(profile_url)
        if not handle:
            return CreatorProfile(platform="instagram")
        if not self._ensure_browser():
            return CreatorProfile(
                creator_id=f"ig_{handle}",
                name=handle,
                handle=f"@{handle}",
                platform="instagram",
                profile_url=profile_url,
                source="instagram_no_playwright",
                confidence=0.1,
                observed_or_inferred="Inferred",
            )
        data = self._extract_profile_from_page(handle, timeout_ms=timeout_ms)
        if not data:
            return CreatorProfile(
                creator_id=f"ig_{handle}",
                name=handle,
                handle=f"@{handle}",
                platform="instagram",
                profile_url=profile_url,
                collected_at=datetime.now().isoformat(),
                source="instagram_blocked_or_logged_out",
                confidence=0.15,
                observed_or_inferred="Inferred",
            )
        return CreatorProfile(
            creator_id=f"ig_{handle}",
            name=data["full_name"] or handle,
            handle=f"@{handle}",
            platform="instagram",
            profile_url=f"https://www.instagram.com/{handle}/",
            followers=data["followers"],
            total_posts=data.get("posts") or None,
            bio=data.get("bio", "")[:300],
            collected_at=datetime.now().isoformat(),
            source="instagram_playwright_session",
            confidence=0.78 if data["followers"] else 0.3,
            observed_or_inferred="Observed" if data["followers"] else "Inferred",
        )

    def verify_login_interactive_state(self, timeout_ms: int = 8000) -> Dict[str, Any]:
        """Open the saved session and check whether Instagram looks logged in."""
        result = {
            "platform": "instagram",
            "user_data_dir": str(self.user_data_dir),
            "session_dir_exists": self.user_data_dir.exists() and any(self.user_data_dir.iterdir()),
            "status": "unknown",
            "url": "",
            "message": "",
        }
        if not result["session_dir_exists"]:
            result["status"] = "needs_login"
            result["message"] = "No browser state directory found."
            return result
        if not self._ensure_browser():
            result["status"] = "unavailable"
            result["message"] = "Playwright browser unavailable."
            return result
        try:
            self._page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=timeout_ms)
            self._page.wait_for_timeout(1500)
            url = self._page.evaluate("window.location.href")
            body = self._page.inner_text("body")
            result["url"] = url
            low = (url + "\n" + body).lower()
            if "/accounts/login" in low or "log in" in low or "登录" in low:
                result["status"] = "needs_login"
                result["message"] = "Instagram redirected to login or shows login UI."
            else:
                result["status"] = "maybe_ready"
                result["message"] = "Instagram did not redirect to login; profile extraction may still be rate limited."
        except Exception as exc:
            result["status"] = "error"
            result["message"] = str(exc)[:300]
        finally:
            self._close_browser()
        return result

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        """Not supported without playing post extraction."""
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def health_check(self) -> Dict[str, Any]:
        if self.user_data_dir.exists() and any(self.user_data_dir.iterdir()):
            return {
                "platform": "instagram",
                "status": "ready",
                "message": f"Browser state exists at {self.user_data_dir}. Login once with: python instagram_source.py --login",
            }
        return {
            "platform": "instagram",
            "status": "needs_login",
            "message": "No browser state found. Run: python instagram_source.py --login to authenticate once",
        }


def default_instagram_user_data_dir() -> Path:
    return _IG_USER_DATA_DIR


def _extract_handle(url: str) -> str:
    for pattern in [r"instagram\.com/([A-Za-z0-9._-]+)/?", r"@?([A-Za-z0-9._-]+)"]:
        m = re.search(pattern, url)
        if m:
            handle = m.group(1).lower()
            if handle not in ("reel", "p", "tv", "explore", "www", "stories"):
                return handle
    return ""


if __name__ == "__main__":
    if "--login" in sys.argv:
        src = InstagramDataSource()
        src.login_interactive()
    else:
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("handle", nargs="?", default="lumoshelmet")
        args = parser.parse_args()
        src = InstagramDataSource()
        profile = src.fetch_profile(f"https://www.instagram.com/{args.handle}/")
        print(f"\nName: {profile.name}")
        print(f"Handle: @{profile.handle}")
        print(f"Followers: {profile.followers}")
        print(f"Bio: {profile.bio}")
        print(f"Source: {profile.source}")
        print(f"Confidence: {profile.confidence}")

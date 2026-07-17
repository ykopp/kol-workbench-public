"""Small-batch Instagram enrichment using a dedicated Playwright login session."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Optional

import sys

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import CreatorProfile
from .instagram_source import InstagramDataSource, default_instagram_user_data_dir


class InstagramSessionEnrichmentSource:
    """Enrich Instagram candidates from a user-owned browser profile.

    This uses a dedicated Playwright profile, not Atlas or Chrome cookies.
    """

    def __init__(
        self,
        user_data_dir: Optional[Path] = None,
        max_profiles: int = 5,
        headless: bool = False,
    ):
        self.user_data_dir = Path(user_data_dir) if user_data_dir else default_instagram_user_data_dir()
        self.max_profiles = max_profiles
        self.headless = headless
        self.last_summary: dict[str, Any] = {}

    def has_session(self) -> bool:
        return self.user_data_dir.exists() and any(self.user_data_dir.iterdir())

    def enrich_profiles(self, profiles: Iterable[CreatorProfile]) -> list[CreatorProfile]:
        profiles = list(profiles)
        summary = {
            "enriched_at": datetime.now().isoformat(),
            "provider": "playwright_persistent_session",
            "user_data_dir": str(self.user_data_dir),
            "session_available": self.has_session(),
            "attempted": 0,
            "enriched": 0,
            "skipped": 0,
            "errors": [],
        }
        if not summary["session_available"]:
            self.last_summary = summary
            return [self._with_note(p, "instagram session enrichment skipped: login state missing") for p in profiles]

        source = InstagramDataSource(user_data_dir=self.user_data_dir, headless=self.headless)
        enriched: list[CreatorProfile] = []
        try:
            for profile in profiles:
                if profile.platform != "instagram":
                    enriched.append(profile)
                    continue
                if summary["attempted"] >= self.max_profiles:
                    summary["skipped"] += 1
                    enriched.append(self._with_note(profile, "instagram session enrichment skipped: max profile limit reached"))
                    continue
                profile_url = profile.profile_url or (
                    f"https://www.instagram.com/{profile.handle.strip('@')}/" if profile.handle else ""
                )
                if not profile_url:
                    summary["skipped"] += 1
                    enriched.append(self._with_note(profile, "instagram session enrichment skipped: missing profile URL"))
                    continue
                summary["attempted"] += 1
                try:
                    fetched = source.fetch_profile_keep_open(profile_url, timeout_ms=10000)
                    if fetched.followers:
                        profile.followers = fetched.followers
                        profile.total_posts = fetched.total_posts or profile.total_posts
                        profile.bio = self._join_notes(profile.bio, fetched.bio)
                        profile.confidence = max(profile.confidence, 0.76)
                        profile.observed_or_inferred = "Observed"
                        profile.source = f"{profile.source}+instagram_session" if profile.source else "instagram_session"
                        summary["enriched"] += 1
                    else:
                        summary["errors"].append(f"{profile_url}: {fetched.source}")
                        profile = self._with_note(profile, f"instagram session returned no follower data: {fetched.source}")
                    enriched.append(profile)
                except Exception as exc:
                    summary["errors"].append(f"{profile_url}: {str(exc)[:180]}")
                    enriched.append(self._with_note(profile, "instagram session enrichment failed"))
        finally:
            source._close_browser()
        self.last_summary = summary
        return enriched

    def _with_note(self, profile: CreatorProfile, note: str) -> CreatorProfile:
        profile.bio = self._join_notes(profile.bio, note)
        return profile

    def _join_notes(self, existing: str, note: str) -> str:
        note = (note or "").strip()
        if not note:
            return existing or ""
        if not existing:
            return note
        if note in existing:
            return existing
        return f"{existing} | {note}"

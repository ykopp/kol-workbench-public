"""Free Instagram profile enrichment.

Uses Instaloader when available. This is intentionally optional and conservative:
network failures, rate limits, or missing dependencies return the original
profiles with quality notes instead of failing the L1 pipeline.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, List, Optional

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from .base import BaseDataSource


class InstagramFreeEnrichmentSource(BaseDataSource):
    """Enrich Instagram candidates with public profile metadata."""

    platform_key = "instagram_free_enrichment"

    def __init__(self, max_profiles: int = 3, sleep: bool = False, request_timeout: float = 8.0):
        self.max_profiles = max_profiles
        self.sleep = sleep
        self.request_timeout = request_timeout
        self.last_summary: dict[str, Any] = {}

    def search(self, query: str = "", max_results: int = 20) -> List[dict[str, Any]]:
        return []

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def enrich_profiles(self, profiles: Iterable[CreatorProfile]) -> list[CreatorProfile]:
        profiles = list(profiles)
        summary = {
            "enriched_at": datetime.now().isoformat(),
            "provider": "instaloader",
            "attempted": 0,
            "enriched": 0,
            "skipped": 0,
            "errors": [],
            "dependency_available": False,
        }
        try:
            import instaloader  # type: ignore
        except Exception as exc:
            summary["errors"].append(f"instaloader_unavailable: {exc}")
            self.last_summary = summary
            return [self._with_note(p, "instaloader unavailable; enrichment skipped") for p in profiles]

        summary["dependency_available"] = True
        loader = instaloader.Instaloader(
            download_pictures=False,
            download_videos=False,
            download_video_thumbnails=False,
            download_geotags=False,
            download_comments=False,
            save_metadata=False,
            compress_json=False,
            quiet=True,
            sleep=self.sleep,
            max_connection_attempts=1,
            request_timeout=self.request_timeout,
        )
        enriched: list[CreatorProfile] = []
        for profile in profiles:
            if profile.platform != "instagram":
                enriched.append(profile)
                continue
            if summary["attempted"] >= self.max_profiles:
                summary["skipped"] += 1
                enriched.append(self._with_note(profile, "enrichment skipped: max profile limit reached"))
                continue
            handle = (profile.handle or "").strip().lstrip("@")
            if not handle:
                summary["skipped"] += 1
                enriched.append(self._with_note(profile, "enrichment skipped: missing handle"))
                continue
            summary["attempted"] += 1
            try:
                ig_profile = instaloader.Profile.from_username(loader.context, handle)
                profile.followers = getattr(ig_profile, "followers", None) or profile.followers
                profile.total_posts = getattr(ig_profile, "mediacount", None) or profile.total_posts
                if getattr(ig_profile, "biography", ""):
                    profile.bio = self._join_notes(profile.bio, f"IG bio: {ig_profile.biography[:240]}")
                if getattr(ig_profile, "external_url", "") and not profile.contact_info:
                    profile.contact_info = ig_profile.external_url
                profile.confidence = max(profile.confidence, 0.72)
                profile.observed_or_inferred = "Observed"
                profile.source = f"{profile.source}+instaloader" if profile.source else "instaloader"
                summary["enriched"] += 1
                enriched.append(profile)
            except Exception as exc:
                summary["errors"].append(f"@{handle}: {str(exc)[:180]}")
                enriched.append(self._with_note(profile, f"instaloader enrichment failed for @{handle}"))
        self.last_summary = summary
        return enriched

    def _with_note(self, profile: CreatorProfile, note: str) -> CreatorProfile:
        profile.bio = self._join_notes(profile.bio, note)
        return profile

    def _join_notes(self, existing: str, note: str) -> str:
        if not existing:
            return note
        if note in existing:
            return existing
        return f"{existing} | {note}"

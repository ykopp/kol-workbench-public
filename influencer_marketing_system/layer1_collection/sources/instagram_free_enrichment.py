"""Free Instagram profile enrichment.

Uses Instaloader when available. This is intentionally optional and conservative:
network failures, rate limits, or missing dependencies return the original
profiles with quality notes instead of failing the L1 pipeline.
"""

from __future__ import annotations

import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Iterable, List, Optional

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import parse_compact_number
from .account_classifier import classify_account
from .base import BaseDataSource


class _OpenGraphMetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag.lower() != "meta":
            return
        values = {key.lower(): value or "" for key, value in attrs}
        key = (values.get("property") or values.get("name") or "").lower()
        if key in {"og:description", "description", "og:title"} and values.get("content"):
            self.values.setdefault(key, values["content"])


def parse_instagram_public_metadata(page_html: str) -> dict[str, Any]:
    """Parse follower and post counts exposed in Instagram Open Graph metadata."""
    parser = _OpenGraphMetaParser()
    parser.feed(page_html or "")
    description = parser.values.get("og:description") or parser.values.get("description") or ""

    def count(label: str) -> Optional[int]:
        match = re.search(rf"([\d.,]+\s*[KMB]?)\s+{label}\b", description, flags=re.I)
        return parse_compact_number(match.group(1)) if match else None

    name_match = re.search(r"videos from\s+(.+?)\s+\(@", description, flags=re.I)
    handle_match = re.search(r"\(@([A-Za-z0-9._-]+)\)", description)
    return {
        "followers": count("Followers"),
        "following": count("Following"),
        "total_posts": count("Posts"),
        "display_name": name_match.group(1).strip() if name_match else "",
        "handle": handle_match.group(1) if handle_match else "",
        "description": description,
    }


class InstagramFreeEnrichmentSource(BaseDataSource):
    """Enrich Instagram candidates with public profile metadata."""

    platform_key = "instagram_free_enrichment"

    def __init__(
        self,
        max_profiles: int = 3,
        sleep: bool = False,
        request_timeout: float = 8.0,
        public_fetcher: Optional[Any] = None,
    ):
        self.max_profiles = max_profiles
        self.sleep = sleep
        self.request_timeout = request_timeout
        self.public_fetcher = public_fetcher or self._fetch_public_html
        self.last_summary: dict[str, Any] = {}

    def search(self, query: str = "", max_results: int = 20) -> List[dict[str, Any]]:
        return []

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def _fetch_public_html(self, profile_url: str) -> str:
        request = urllib.request.Request(
            profile_url,
            headers={
                # Instagram currently exposes Open Graph profile metadata to its
                # generic public crawler response, but not to its app-shell response.
                "User-Agent": "Mozilla/5.0",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(request, timeout=self.request_timeout) as response:
            return response.read().decode("utf-8", errors="ignore")

    def fetch_public_profile_metadata(self, profile_url: str) -> dict[str, Any]:
        return parse_instagram_public_metadata(self.public_fetcher(profile_url))

    def enrich_profiles_public(self, profiles: Iterable[CreatorProfile]) -> list[CreatorProfile]:
        """Enrich profiles from public page metadata without login or API credentials."""
        profiles = list(profiles)
        targets = [
            profile
            for profile in profiles
            if profile.platform == "instagram" and profile.profile_url and profile.handle
        ][: self.max_profiles]
        summary: dict[str, Any] = {
            "enriched_at": datetime.now().isoformat(),
            "provider": "instagram_public_open_graph",
            "attempted": len(targets),
            "enriched": 0,
            "followers_enriched": 0,
            "skipped": max(0, len(profiles) - len(targets)),
            "errors": [],
        }
        metadata_by_id: dict[str, dict[str, Any]] = {}
        if targets:
            with ThreadPoolExecutor(max_workers=min(4, len(targets))) as executor:
                futures = {
                    executor.submit(self.fetch_public_profile_metadata, profile.profile_url): profile
                    for profile in targets
                }
                for future in as_completed(futures):
                    profile = futures[future]
                    try:
                        metadata = future.result()
                    except Exception as exc:
                        summary["errors"].append(f"@{profile.handle}: {str(exc)[:180]}")
                        continue
                    returned_handle = str(metadata.get("handle") or "").strip().lstrip("@")
                    requested_handle = profile.handle.strip().lstrip("@")
                    if returned_handle and returned_handle.casefold() != requested_handle.casefold():
                        summary["errors"].append(
                            f"@{profile.handle}: public metadata handle mismatch (@{returned_handle})"
                        )
                        continue
                    if not any(metadata.get(key) is not None for key in ("followers", "total_posts")):
                        summary["errors"].append(f"@{profile.handle}: public metadata unavailable")
                        continue
                    metadata_by_id[profile.creator_id] = metadata

        for profile in profiles:
            metadata = metadata_by_id.get(profile.creator_id)
            if not metadata:
                continue
            if metadata.get("followers") is not None:
                profile.followers = metadata["followers"]
                summary["followers_enriched"] += 1
            if metadata.get("total_posts") is not None:
                profile.total_posts = metadata["total_posts"]
            display_name = str(metadata.get("display_name") or "").strip()
            if display_name and (not profile.name or profile.name == f"@{profile.handle}"):
                profile.name = display_name
            classification = classify_account(
                name=profile.name,
                handle=profile.handle,
                evidence_text=str(metadata.get("description") or ""),
                allow_person_name=True,
            )
            if classification.kol_eligibility == "excluded" or (
                profile.account_type == "unknown" and classification.account_type == "creator"
            ):
                profile.account_type = classification.account_type
                profile.account_type_confidence = classification.confidence
                profile.account_type_reason = classification.reason
                profile.kol_eligibility = classification.kol_eligibility
            profile.confidence = max(profile.confidence, 0.70)
            profile.observed_or_inferred = "Observed"
            profile.source = (
                f"{profile.source}+instagram_public_meta"
                if profile.source
                else "instagram_public_meta"
            )
            summary["enriched"] += 1
        self.last_summary = summary
        return profiles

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

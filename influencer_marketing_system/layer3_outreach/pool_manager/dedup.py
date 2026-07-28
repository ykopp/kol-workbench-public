"""Multi-dimensional deduplication engine for creator profiles.

Deduplicates across:
- Profile URL (exact match)
- Creator handle (platform-normalized)
- Channel ID (from URL patterns)
- Content fingerprint (name + platform similarity)
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import re
from dataclasses import replace
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse, urlunparse

from influencer_marketing_system.shared.models import CreatorProfile


def normalize_for_dedup(profile: CreatorProfile) -> str:
    """Generate a canonical dedup key for a profile.

    Returns a composite key: platform:handle (normalized)
    """
    platform = profile.platform.lower().strip()
    handle = profile.handle.lower().strip().lstrip("@") if profile.handle else ""

    if not handle:
        # Fallback to extracting from profile_url
        handle = _extract_handle_from_url(profile.profile_url, platform)

    # Also try name as fallback
    if not handle and profile.name:
        handle = profile.name.lower()

    handle = _compact_identity(handle)
    return f"{platform}:{handle}" if handle else f"{platform}:{hash(profile.profile_url) & 0x7FFFFFFF}"


def _extract_handle_from_url(url: str, platform: str) -> str:
    """Extract handle from a platform profile URL."""
    if not url:
        return ""
    patterns = {
        "youtube": r"youtube\.com/(?:@|channel/|c/|user/)([A-Za-z0-9._-]+)",
        "instagram": r"instagram\.com/([A-Za-z0-9._-]+)",
        "tiktok": r"tiktok\.com/@([A-Za-z0-9._-]+)",
    }
    pat = patterns.get(platform, r"(?:@|/)([A-Za-z0-9._-]+)")
    m = re.search(pat, url)
    return m.group(1).lower().strip() if m else ""


def _compact_identity(value: str) -> str:
    """Normalize common handle/name punctuation for cross-source matching."""
    return re.sub(r"[^a-z0-9]", "", value.lower())


def normalize_profile_url(url: str) -> str:
    """Normalize a profile URL for comparison."""
    if not url:
        return ""
    url = url.strip().rstrip("/").lower()
    if "://" not in url:
        url = "https://" + url.lstrip("/")
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").removeprefix("www.").removeprefix("m.")
    path = parsed.path.rstrip("/")
    if hostname in {"youtube.com", "instagram.com", "tiktok.com"}:
        path = re.sub(r"/(videos|about|featured)$", "", path)
    return urlunparse(("https", hostname, path, "", "", ""))


def _merge_duplicate_profiles(
    first: CreatorProfile,
    second: CreatorProfile,
    preferred_creator_ids: Set[str],
) -> CreatorProfile:
    """Keep the evidence-linked identity while filling it with stronger public data."""
    first_preferred = first.creator_id in preferred_creator_ids
    second_preferred = second.creator_id in preferred_creator_ids
    if first_preferred != second_preferred:
        winner, other = (first, second) if first_preferred else (second, first)
    else:
        def rank(profile: CreatorProfile) -> tuple[int, float, int]:
            followers = profile.followers if isinstance(profile.followers, int) else 0
            return followers, float(profile.confidence or 0), int(bool(profile.profile_url))

        winner, other = (first, second) if rank(first) >= rank(second) else (second, first)

    merged = replace(winner)
    merged.followers = max(
        (value for value in (first.followers, second.followers) if isinstance(value, int)),
        default=None,
    )
    merged.total_posts = max(
        (value for value in (first.total_posts, second.total_posts) if isinstance(value, int)),
        default=None,
    )
    merged.content_categories = list(dict.fromkeys(first.content_categories + second.content_categories))
    merged.collab_brand_list = list(dict.fromkeys(first.collab_brand_list + second.collab_brand_list))
    merged.is_brand_collab = first.is_brand_collab or second.is_brand_collab
    merged.confidence = max(float(first.confidence or 0), float(second.confidence or 0))

    for field in (
        "name", "handle", "profile_url", "market", "bio", "contact_info",
        "brand_relationship", "collected_at", "source",
    ):
        if not getattr(merged, field):
            setattr(merged, field, getattr(other, field))
    if other.account_type_confidence > merged.account_type_confidence:
        for field in (
            "account_type", "account_type_confidence", "account_type_reason", "kol_eligibility",
        ):
            setattr(merged, field, getattr(other, field))
    if other.observed_or_inferred == "Observed":
        merged.observed_or_inferred = "Observed"
    return merged


def deduplicate(
    profiles: List[CreatorProfile],
    strict: bool = True,
    preferred_creator_ids: Optional[Set[str]] = None,
) -> Tuple[List[CreatorProfile], List[Dict[str, Any]]]:
    """Deduplicate a list of creator profiles.

    Args:
        profiles: List of profiles to deduplicate.
        strict: If True, keep the profile with highest followers. If False, merge data.

    Returns:
        Tuple of (deduplicated_profiles, removed_report).
    """
    preferred_creator_ids = preferred_creator_ids or set()
    seen: Dict[str, CreatorProfile] = {}
    removed: List[Dict[str, Any]] = []

    for p in profiles:
        key = normalize_for_dedup(p)

        if key in seen:
            existing = seen[key]
            # Merge or keep the better one
            if strict:
                merged = _merge_duplicate_profiles(existing, p, preferred_creator_ids)
                removed_profile = p if merged.creator_id == existing.creator_id else existing
                seen[key] = merged
                removed.append({
                    "kept": merged.name,
                    "removed": removed_profile.name,
                    "reason": "保留证据身份并合并较完整数据",
                    "dedup_key": key,
                })
            else:
                # Merge: keep higher followers, merge categories
                pf = int(p.followers) if p.followers and str(p.followers).isdigit() else 0
                ef = int(existing.followers) if existing.followers and str(existing.followers).isdigit() else 0
                merged = existing
                if pf > ef:
                    merged = p
                # Merge content categories
                merged_cats = set(existing.content_categories) | set(p.content_categories)
                merged.content_categories = list(merged_cats)
                # Merge collab brands
                merged_brands = set(existing.collab_brand_list) | set(p.collab_brand_list)
                merged.collab_brand_list = list(merged_brands)
                seen[key] = merged
                removed.append({
                    "kept": merged.name,
                    "removed": p.name if merged == existing else existing.name,
                    "reason": "数据合并",
                    "dedup_key": key,
                })
        else:
            seen[key] = p

    # Also check URL-level duplicates
    url_map: Dict[str, CreatorProfile] = {}
    for key, p in list(seen.items()):
        url_norm = normalize_profile_url(p.profile_url)
        if not url_norm:
            continue
        if url_norm in url_map:
            # URL collision - same URL, different keys
            existing = url_map[url_norm]
            merged = _merge_duplicate_profiles(existing, p, preferred_creator_ids)
            existing_key = next(k for k, v in seen.items() if v == existing)
            del seen[existing_key]
            if key in seen:
                del seen[key]
            merged_key = normalize_for_dedup(merged)
            seen[merged_key] = merged
            url_map[url_norm] = merged
            removed.append({
                "kept": merged.name,
                "removed": p.name if merged.creator_id == existing.creator_id else existing.name,
                "reason": "URL重复",
                "dedup_key": url_norm,
            })
        else:
            url_map[url_norm] = p

    return list(seen.values()), removed


def find_duplicates(
    profiles: List[CreatorProfile],
) -> List[Tuple[CreatorProfile, CreatorProfile, str]]:
    """Find duplicate pairs without removing anything."""
    duplicates = []
    seen: Dict[str, CreatorProfile] = {}

    for p in profiles:
        key = normalize_for_dedup(p)
        if key in seen:
            duplicates.append((seen[key], p, f"同平台同Handle: {key}"))
        else:
            seen[key] = p

    # URL duplicates
    url_map: Dict[str, CreatorProfile] = {}
    for p in profiles:
        url_norm = normalize_profile_url(p.profile_url)
        if url_norm and url_norm in url_map:
            existing = url_map[url_norm]
            if existing.creator_id != p.creator_id:
                duplicates.append((existing, p, f"同URL: {url_norm}"))
        else:
            url_map[url_norm] = p

    return duplicates

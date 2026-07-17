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
        "youtube": r"youtube\.com/@([A-Za-z0-9._-]+)",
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
    parsed = urlparse(url)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", "", ""))


def deduplicate(
    profiles: List[CreatorProfile],
    strict: bool = True,
) -> Tuple[List[CreatorProfile], List[Dict[str, Any]]]:
    """Deduplicate a list of creator profiles.

    Args:
        profiles: List of profiles to deduplicate.
        strict: If True, keep the profile with highest followers. If False, merge data.

    Returns:
        Tuple of (deduplicated_profiles, removed_report).
    """
    seen: Dict[str, CreatorProfile] = {}
    removed: List[Dict[str, Any]] = []

    for p in profiles:
        key = normalize_for_dedup(p)

        if key in seen:
            existing = seen[key]
            # Merge or keep the better one
            if strict:
                pf = int(p.followers) if p.followers and str(p.followers).isdigit() else 0
                ef = int(existing.followers) if existing.followers and str(existing.followers).isdigit() else 0
                if pf > ef:
                    removed.append({
                        "kept": p.name,
                        "removed": existing.name,
                        "reason": f"粉丝量更高 ({p.followers} > {existing.followers})",
                        "dedup_key": key,
                    })
                    seen[key] = p
                else:
                    removed.append({
                        "kept": existing.name,
                        "removed": p.name,
                        "reason": f"已有粉丝量更高 ({existing.followers} >= {p.followers})",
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
            pf2 = int(p.followers) if p.followers and str(p.followers).isdigit() else 0
            ef2 = int(existing.followers) if existing.followers and str(existing.followers).isdigit() else 0
            if pf2 > ef2:
                del seen[next(k for k, v in seen.items() if v == existing)]
                url_map[url_norm] = p
            else:
                del seen[key]
            removed.append({
                "kept": url_map[url_norm].name,
                "removed": p.name,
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

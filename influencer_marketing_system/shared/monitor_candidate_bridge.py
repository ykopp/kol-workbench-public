"""Convert monitor mentions into evidence-first KOL discovery candidates.

The adapter is deliberately conservative: a mention is accepted only when it
has a public evidence URL, a traceable social identity, and evidence that the
author is an individual creator. It never derives demographic or location data.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit, urlunsplit

from influencer_marketing_system.layer1_collection.sources.account_classifier import (
    classify_account,
)


NON_CREATOR_TYPES = {
    "brand",
    "business",
    "company",
    "ibd",
    "ibd_retailer",
    "media",
    "media_publisher",
    "organization",
    "organisation",
    "official",
    "publisher",
    "retailer",
    "shop",
    "store",
}
PLATFORM_ALIASES = {
    "ig": "instagram",
    "instagram": "instagram",
    "tk": "tiktok",
    "tiktok": "tiktok",
    "youtube": "youtube",
    "youtube_shorts": "youtube",
    "yt": "youtube",
    "reddit": "reddit",
    "twitter": "x",
    "x": "x",
    "facebook": "facebook",
    "fb": "facebook",
    "linkedin": "linkedin",
    "twitch": "twitch",
}
PLATFORM_HOSTS = {
    "instagram": ("instagram.com",),
    "tiktok": ("tiktok.com",),
    "youtube": ("youtube.com", "youtu.be"),
    "reddit": ("reddit.com",),
    "x": ("x.com", "twitter.com"),
    "facebook": ("facebook.com", "fb.com"),
    "linkedin": ("linkedin.com",),
    "twitch": ("twitch.tv",),
}
PROFILE_URL_BUILDERS = {
    "instagram": "https://www.instagram.com/{handle}/",
    "tiktok": "https://www.tiktok.com/@{handle}",
    "youtube": "https://www.youtube.com/@{handle}",
    "reddit": "https://www.reddit.com/user/{handle}/",
    "x": "https://x.com/{handle}",
    "facebook": "https://www.facebook.com/{handle}",
    "linkedin": "https://www.linkedin.com/in/{handle}/",
    "twitch": "https://www.twitch.tv/{handle}",
}


@dataclass(frozen=True)
class MentionCandidateDecision:
    """One deterministic conversion decision."""

    accepted: bool
    candidate: dict[str, Any] | None = None
    reason_code: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted": self.accepted,
            "candidate": self.candidate,
            "reason_code": self.reason_code,
            "reason": self.reason,
        }


def _text(value: Any) -> str:
    return str(value or "").strip()


def _first_text(mention: Mapping[str, Any], fields: Iterable[str]) -> str:
    for field in fields:
        value = _text(mention.get(field))
        if value:
            return value
    return ""


def _as_list(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple, set)):
        values = value
    elif isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
            values = parsed if isinstance(parsed, list) else [value]
        except json.JSONDecodeError:
            values = [value]
    else:
        values = [value]
    result: list[str] = []
    for item in values:
        text = _text(item)
        if text and text not in result:
            result.append(text)
    return result


def _public_url(value: Any) -> str:
    """Return a canonical public HTTP(S) URL, or an empty string."""
    raw = _text(value)
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        hostname = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not hostname:
        return ""
    if hostname == "localhost" or hostname.endswith((".local", ".invalid", ".test")):
        return ""
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        address = None
    if address and not address.is_global:
        return ""
    netloc = hostname
    try:
        port = parsed.port
    except ValueError:
        return ""
    if port:
        default_port = (parsed.scheme.lower() == "http" and port == 80) or (
            parsed.scheme.lower() == "https" and port == 443
        )
        if not default_port:
            netloc = f"{hostname}:{port}"
    path = re.sub(r"/{2,}", "/", parsed.path) or "/"
    return urlunsplit((parsed.scheme.lower(), netloc, path, parsed.query, ""))


def _platform(mention: Mapping[str, Any], profile_url: str) -> tuple[str, str]:
    raw = _first_text(mention, ("platform", "social_platform"))
    normalized_raw = raw.lower().strip().replace(" ", "_")
    if normalized_raw.startswith("r/"):
        normalized_raw = "reddit"
    platform = PLATFORM_ALIASES.get(normalized_raw, "")
    if platform:
        return platform, raw

    host = (urlsplit(profile_url).hostname or "").lower()
    for candidate, domains in PLATFORM_HOSTS.items():
        if any(host == domain or host.endswith(f".{domain}") for domain in domains):
            return candidate, raw

    source = _text(mention.get("source"))
    source_platform = PLATFORM_ALIASES.get(source.lower().strip().replace(" ", "_"), "")
    if source_platform:
        return source_platform, raw or source
    return normalized_raw, raw


def _clean_handle(value: Any) -> str:
    handle = _text(value).lstrip("@").strip("/")
    if not handle or "/" in handle or "\\" in handle or any(char.isspace() for char in handle):
        return ""
    return handle


def _handle_from_profile(profile_url: str, platform: str) -> str:
    if not profile_url:
        return ""
    parts = [part for part in urlsplit(profile_url).path.split("/") if part]
    if not parts:
        return ""
    if platform == "youtube" and parts[0].lower() in {"channel", "c", "user"}:
        return _clean_handle(parts[1] if len(parts) > 1 else "")
    if platform == "reddit" and parts[0].lower() in {"u", "user"}:
        return _clean_handle(parts[1] if len(parts) > 1 else "")
    if platform == "linkedin" and parts[0].lower() in {"in", "company"}:
        return _clean_handle(parts[1] if len(parts) > 1 else "")
    return _clean_handle(parts[0])


def _profile_url(mention: Mapping[str, Any], platform: str, handle: str) -> str:
    explicit = _first_text(
        mention,
        (
            "author_profile_url",
            "creator_profile_url",
            "channel_url",
            "profile_url",
            "author_url",
        ),
    )
    if explicit:
        return _public_url(explicit)
    channel_id = _first_text(mention, ("channel_id", "author_channel_id"))
    if platform == "youtube" and channel_id and re.fullmatch(r"[A-Za-z0-9_-]+", channel_id):
        return f"https://www.youtube.com/channel/{channel_id}"
    builder = PROFILE_URL_BUILDERS.get(platform)
    return builder.format(handle=handle) if builder and handle else ""


def _host_matches_platform(profile_url: str, platform: str) -> bool:
    domains = PLATFORM_HOSTS.get(platform)
    if not domains:
        return True
    host = (urlsplit(profile_url).hostname or "").lower()
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def _confidence(value: Any, default: float) -> float:
    if isinstance(value, str):
        named = {"high": 0.85, "medium": 0.65, "low": 0.4}
        if value.strip().lower() in named:
            return named[value.strip().lower()]
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return default
    if numeric > 1:
        numeric /= 100
    return round(max(0.0, min(1.0, numeric)), 2)


def _creator_id(platform: str, handle: str, profile_url: str) -> str:
    compact_handle = re.sub(r"[^a-z0-9_]+", "_", handle.lower()).strip("_")
    if compact_handle:
        return f"{platform}_{compact_handle}"
    digest = hashlib.sha256(profile_url.lower().encode("utf-8")).hexdigest()[:16]
    return f"{platform}_{digest}"


def _reject(code: str, reason: str) -> MentionCandidateDecision:
    return MentionCandidateDecision(False, reason_code=code, reason=reason)


def convert_monitor_mention(mention: Mapping[str, Any]) -> MentionCandidateDecision:
    """Convert one monitor mention into a discovery candidate decision."""
    source_raw = _first_text(mention, ("source_url", "url", "mention_url"))
    if not source_raw:
        return _reject("missing_source_url", "The mention has no public source URL.")
    if not _public_url(source_raw):
        return _reject("invalid_source_url", "The mention source URL is not a public HTTP(S) URL.")
    # The untouched URL is the evidence artifact. Canonicalization is validation-only.
    source_url = source_raw

    explicit_profile = _first_text(
        mention,
        ("author_profile_url", "creator_profile_url", "channel_url", "profile_url", "author_url"),
    )
    provisional_profile = _public_url(explicit_profile) if explicit_profile else ""
    platform, raw_platform = _platform(mention, provisional_profile)
    if not platform:
        return _reject("missing_platform", "The creator's social platform is not identified.")

    handle = _clean_handle(
        _first_text(
            mention,
            ("author_handle", "creator_handle", "channel_handle", "author_username", "username"),
        )
    )
    profile_url = _profile_url(mention, platform, handle)
    if explicit_profile and not profile_url:
        return _reject("invalid_profile_url", "The creator profile URL is not a public HTTP(S) URL.")
    if not profile_url:
        return _reject(
            "missing_author_identity",
            "A public creator profile, handle, or channel ID is required; hashes are not identities.",
        )
    if not _host_matches_platform(profile_url, platform):
        return _reject(
            "profile_platform_mismatch",
            "The creator profile URL does not match the stated social platform.",
        )
    handle = handle or _handle_from_profile(profile_url, platform)
    name = _first_text(
        mention,
        ("author_name", "creator_name", "channel_title", "channel_name", "display_name", "author"),
    )
    if not handle and not name:
        return _reject("missing_author_identity", "The mention does not expose a traceable author identity.")
    name = name or (f"@{handle}" if handle else "")

    explicit_type = _first_text(mention, ("account_type", "author_type", "entity_type")).lower()
    if explicit_type in NON_CREATOR_TYPES:
        return _reject(
            f"excluded_{explicit_type}",
            f"The mention identifies the author as {explicit_type}, not an individual creator.",
        )

    evidence_text = " ".join(
        filter(
            None,
            (
                _first_text(mention, ("author_bio", "creator_bio", "bio")),
                _text(mention.get("title")),
                _text(mention.get("content_excerpt")),
                _text(mention.get("account_type_reason")),
            ),
        )
    )
    classification = classify_account(name=name, handle=handle, evidence_text=evidence_text)
    if classification.kol_eligibility == "excluded":
        return _reject(
            f"excluded_{classification.account_type}",
            classification.reason or "Public evidence indicates a non-creator account.",
        )
    if classification.account_type != "creator":
        return _reject(
            "personal_creator_unconfirmed",
            (
                classification.reason
                or "The imported account type alone is insufficient; public content must support a personal creator classification."
            ),
        )

    query = _first_text(mention, ("query", "source_query", "search_query"))
    run_id = _first_text(mention, ("run_id", "source_run_id"))
    sources = _as_list(mention.get("sources"))
    source = _first_text(mention, ("source", "collector")) or platform
    if source not in sources:
        sources.append(source)
    source_urls = _as_list(mention.get("source_urls"))
    if source_url not in source_urls:
        source_urls.append(source_url)
    queries = _as_list(mention.get("queries"))
    if query and query not in queries:
        queries.append(query)

    observed_at = _first_text(mention, ("captured_at", "collected_at", "last_seen_at"))
    mention_confidence = _confidence(mention.get("confidence"), 0.65)
    account_confidence = _confidence(
        mention.get("account_type_confidence"),
        classification.confidence if classification.account_type == "creator" else mention_confidence,
    )
    reason = _text(mention.get("account_type_reason")) or classification.reason
    source_file = _first_text(mention, ("source_file", "artifact_path"))
    provenance = {
        "run_id": run_id,
        "sources": sources,
        "source_urls": source_urls,
        "queries": queries,
        "content_hash": _text(mention.get("content_hash")),
        "captured_at": observed_at,
    }
    candidate = {
        "creator_id": _creator_id(platform, handle, profile_url),
        "name": name,
        "handle": f"@{handle}" if handle else "",
        "platform": platform,
        "profile_url": profile_url,
        "followers": "",
        "market": "",
        "content_categories": "",
        "account_type": "creator",
        "account_type_confidence": round(account_confidence, 2),
        "account_type_reason": reason,
        "kol_eligibility": "needs_review",
        "target_match_status": "not_requested",
        "target_match_score": "",
        "target_evidence_coverage": "",
        "target_match_reasons": "",
        "target_unknown_fields": (
            "creator_age | audience_age | audience_focus | audience_interests | market"
        ),
        "targeting_summary": "",
        "source_pool": ["monitor"],
        "source_file": [source_file] if source_file else [],
        "source_query": queries,
        "source": source,
        "evidence_links": source_urls,
        "needs_review": True,
        "review_status": "pending",
        "reviewed_at": "",
        "collected_at": observed_at,
        "updated_at": observed_at,
        "confidence": round(min(mention_confidence, account_confidence), 2),
        "run_id": run_id,
        "source_run_id": run_id,
        "source_provenance": json.dumps(provenance, ensure_ascii=True, sort_keys=True),
        "mention_platform": raw_platform,
        "evidence_title": _text(mention.get("title")),
        "evidence_excerpt": _text(mention.get("content_excerpt")),
        "published_at": _text(mention.get("published_at")),
    }
    return MentionCandidateDecision(True, candidate=candidate)


def convert_monitor_mentions(mentions: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Batch-convert mentions and return accepted rows plus explicit rejections."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    total = 0
    for index, mention in enumerate(mentions):
        total += 1
        decision = convert_monitor_mention(mention)
        if decision.accepted and decision.candidate is not None:
            accepted.append(decision.candidate)
            continue
        rejected.append(
            {
                "index": index,
                "reason_code": decision.reason_code,
                "reason": decision.reason,
                "source_url": _first_text(mention, ("source_url", "url", "mention_url")),
                "run_id": _first_text(mention, ("run_id", "source_run_id")),
            }
        )
    return {
        "total_count": total,
        "accepted_count": len(accepted),
        "rejected_count": len(rejected),
        "accepted": accepted,
        "rejected": rejected,
    }


def bridge_monitor_mentions(
    mentions: Iterable[Mapping[str, Any]],
    data_store: Any,
    *,
    source_file: str = "",
) -> dict[str, Any]:
    """Convert and persist accepted rows through ``DataStore``'s public API."""
    summary = convert_monitor_mentions(mentions)
    if summary["accepted"]:
        data_store.upsert_discovery_candidates(
            summary["accepted"],
            source_file=source_file,
            source_query="monitor_candidate_bridge",
        )
    return summary


# Clear aliases for callers that use the longer domain name.
convert_mention_to_candidate = convert_monitor_mention
convert_mentions_to_candidates = convert_monitor_mentions

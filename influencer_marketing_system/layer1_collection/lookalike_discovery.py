"""Seed-based public discovery for finding evidence-backed lookalike creators."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from influencer_marketing_system.layer1_collection.sources.account_classifier import classify_account
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import (
    InstagramFreeEnrichmentSource,
)
from influencer_marketing_system.layer1_collection.sources.tiktok_source import TikTokDataSource
from influencer_marketing_system.layer1_collection.sources.youtube_source import YouTubeDataSource
from influencer_marketing_system.layer3_outreach.recommendation.similarity import (
    calculate_creator_similarity_detail,
)
from influencer_marketing_system.scripts.team_quickstart import run_team_quick_search
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.file_lock import exclusive_file_lock
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.targeting import TargetingCriteria
from influencer_marketing_system.shared.utils import (
    extract_handle,
    normalize_url,
    read_jsonl,
    write_jsonl,
)


SUPPORTED_SEED_PLATFORMS = {"youtube", "instagram", "tiktok"}
_TOPIC_STOPWORDS = {
    "about", "also", "and", "are", "channel", "creator", "from", "have", "into",
    "official", "that", "the", "their", "this", "video", "videos", "with", "you",
    "your",
}


@dataclass
class LookalikeSearchResult:
    seed: dict[str, Any]
    rows: list[dict[str, Any]]
    excluded_rows: list[dict[str, Any]]
    run_id: str
    source_run_id: str
    source_mode: str
    topics: list[str]
    warnings: list[str]
    csv_path: str = ""
    tsv_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_seed_platform(profile_url: str) -> str:
    parsed = urlparse(str(profile_url or "").strip())
    host = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/")
    if host == "youtube.com":
        if not re.match(r"^/(?:@[^/]+|channel/[^/]+|c/[^/]+|user/[^/]+)$", path, flags=re.I):
            raise ValueError("YouTube seed must be a channel profile URL, not a video URL")
        return "youtube"
    if host == "instagram.com":
        if not re.match(r"^/[A-Za-z0-9._-]+$", path) or path.lower() in {
            "/reel", "/p", "/tv", "/explore",
        }:
            raise ValueError("Instagram seed must be a creator profile URL, not a post or reel URL")
        return "instagram"
    if host == "tiktok.com":
        if not re.match(r"^/@[A-Za-z0-9._-]+$", path):
            raise ValueError("TikTok seed must be a creator profile URL, not a video URL")
        return "tiktok"
    raise ValueError("KOL link must be a YouTube, Instagram or TikTok profile URL")


def _stable_seed_id(platform: str, profile_url: str, handle: str) -> str:
    identity = handle.strip().lstrip("@").lower() or normalize_url(profile_url).lower()
    digest = hashlib.sha256(f"{platform}|{identity}".encode("utf-8")).hexdigest()[:16]
    return f"seed_{platform}_{digest}"


def _classify_seed(profile: CreatorProfile, evidence_text: str) -> CreatorProfile:
    classification = classify_account(
        name=profile.name,
        handle=profile.handle,
        evidence_text=evidence_text,
    )
    profile.account_type = classification.account_type
    profile.account_type_confidence = classification.confidence
    profile.account_type_reason = classification.reason
    profile.kol_eligibility = classification.kol_eligibility
    return profile


def build_external_seed_profile(
    profile_url: str,
    *,
    market: str = "",
    fetch_content: bool = True,
    max_content_items: int = 6,
) -> tuple[CreatorProfile, list[ContentMetric]]:
    """Hydrate a submitted profile URL using only best-effort public metadata."""
    normalized_url = normalize_url(profile_url)
    platform = detect_seed_platform(normalized_url)
    handle = extract_handle(normalized_url, platform)
    profile = CreatorProfile(
        creator_id=_stable_seed_id(platform, normalized_url, handle),
        name=handle or normalized_url,
        handle=f"@{handle}" if handle else "",
        platform=platform,
        profile_url=normalized_url,
        market=market,
        source="submitted_seed",
        confidence=0.35,
        observed_or_inferred="Inferred",
    )
    metrics: list[ContentMetric] = []
    evidence_text = ""

    if platform == "youtube":
        source = YouTubeDataSource()
        metadata = source.fetch_public_channel_metadata(normalized_url)
        profile.name = str(metadata.get("name") or profile.name)
        profile.bio = str(metadata.get("description") or "")
        profile.followers = metadata.get("followers")
        returned_url = str(metadata.get("channel_url") or metadata.get("creator_url") or "")
        if returned_url:
            profile.profile_url = normalize_url(returned_url)
        returned_handle = str(metadata.get("creator_handle") or "").strip().lstrip("@")
        if returned_handle and not profile.handle:
            profile.handle = f"@{returned_handle}"
        if metadata:
            profile.confidence = 0.72
            profile.observed_or_inferred = "Observed"
            profile.source = "submitted_seed+youtube_public_metadata"
        if fetch_content:
            metrics = source.fetch_content(profile.profile_url, max_items=max_content_items)
        evidence_text = profile.bio + " " + " ".join(metric.title for metric in metrics)
    elif platform == "instagram":
        if not handle:
            raise ValueError("Instagram seed must be a creator profile URL, not a post or reel URL")
        source = InstagramFreeEnrichmentSource(max_profiles=1)
        [profile] = source.enrich_profiles_public([profile])
        evidence_text = profile.bio + " " + profile.account_type_reason
    else:
        if not handle:
            raise ValueError("TikTok seed must be a creator profile URL")
        source = TikTokDataSource()
        fetched = source.fetch_profile(normalized_url)
        fetched.creator_id = profile.creator_id
        fetched.market = market
        profile = fetched
        if fetch_content:
            metrics = source.fetch_content(normalized_url, max_items=max_content_items)
        evidence_text = " ".join(metric.title for metric in metrics)

    content_types = list(
        dict.fromkeys(
            metric.content_type.strip()
            for metric in metrics
            if metric.content_type and metric.content_type.lower() != "other"
        )
    )
    profile.content_categories = content_types
    profile = _classify_seed(profile, evidence_text)
    return profile, metrics


def extract_seed_topics(
    seed: CreatorProfile,
    metrics: Iterable[ContentMetric] = (),
    *,
    user_topics: str = "",
    limit: int = 5,
) -> list[str]:
    """Build bounded discovery terms from user direction and observed seed content."""
    explicit = [
        item.strip()
        for item in re.split(r"[,;|\n，；]+", user_topics or "")
        if item.strip()
    ]
    if explicit:
        return list(dict.fromkeys(explicit))[:limit]

    topics: list[str] = [
        str(value).strip()
        for value in seed.content_categories
        if str(value).strip() and str(value).strip().lower() != "other"
    ]
    corpus = " ".join(
        [seed.bio, *(metric.title for metric in metrics if metric.title)]
    ).lower()
    counts: dict[str, int] = {}
    for token in re.findall(r"[a-z0-9][a-z0-9+-]{3,}", corpus):
        if token in _TOPIC_STOPWORDS or token.isdigit():
            continue
        counts[token] = counts.get(token, 0) + 1
    topics.extend(
        token
        for token, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]
    )
    return list(dict.fromkeys(topics))[:limit]


class SimilaritySearchStore:
    """Keep seed-candidate relation scores separate from the canonical creator profile."""

    def __init__(self, data_root: Path | str, max_runs: int = 200):
        self.path = Path(data_root) / "processed" / "similarity_search_runs.jsonl"
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self.max_runs = max(1, min(int(max_runs), 1000))

    def save(self, record: dict[str, Any]) -> dict[str, Any]:
        with exclusive_file_lock(self.lock_path):
            rows = [row for row in read_jsonl(self.path) if row.get("run_id") != record.get("run_id")]
            rows.append(record)
            write_jsonl(self.path, rows[-self.max_runs :])
        return record

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        return list(reversed(read_jsonl(self.path)[-max(1, int(limit)) :]))


def _same_creator(seed: CreatorProfile, row: dict[str, Any]) -> bool:
    seed_handle = seed.handle.strip().lstrip("@").lower()
    candidate_handle = str(row.get("handle") or "").strip().lstrip("@").lower()
    if seed_handle and candidate_handle and seed.platform == str(row.get("platform") or "").lower():
        return seed_handle == candidate_handle
    return normalize_url(seed.profile_url).rstrip("/").lower() == normalize_url(
        str(row.get("profile_url") or "")
    ).rstrip("/").lower()


def run_lookalike_search(
    *,
    seed_url: str = "",
    seed_profile: CreatorProfile | None = None,
    seed_metrics: Iterable[ContentMetric] = (),
    target_platform: str = "",
    market: str = "",
    user_topics: str = "",
    max_results: int = 20,
    max_queries: int = 6,
    data_root: Path | str,
    simulate: bool = False,
    persist_candidates: bool = True,
    search_results: list[dict[str, str]] | None = None,
    targeting: TargetingCriteria | dict[str, Any] | None = None,
    excluded_creator_ids: Iterable[str] = (),
) -> LookalikeSearchResult:
    """Discover new candidates, then rank them against an external or pool seed."""
    metrics = list(seed_metrics)
    if seed_profile is None:
        if not seed_url:
            raise ValueError("A seed KOL URL or seed profile is required")
        seed_profile, fetched_metrics = build_external_seed_profile(
            seed_url,
            market=market,
            fetch_content=not simulate,
        )
        metrics = metrics or fetched_metrics
    if seed_profile.account_type not in {"creator", "unknown"} or seed_profile.kol_eligibility == "excluded":
        raise ValueError("The submitted seed appears to be a brand, retailer, media or organization account")
    platform = (target_platform or seed_profile.platform).strip().lower()
    if platform not in SUPPORTED_SEED_PLATFORMS:
        raise ValueError("Target platform must be youtube, instagram or tiktok")
    topics = extract_seed_topics(seed_profile, metrics, user_topics=user_topics)
    if not topics:
        raise ValueError("Public seed evidence did not expose usable topics; enter what should be similar")

    source_result = run_team_quick_search(
        platform=platform,
        market=market or seed_profile.market or "Global",
        topic=", ".join(topics),
        max_results=min(100, max(max_results * 3, max_results)),
        max_queries=max_queries,
        data_root=data_root,
        simulate=simulate,
        persist_candidates=False,
        search_results=search_results,
        targeting=targeting,
    )
    ranked: list[dict[str, Any]] = []
    excluded_ids = {str(value).strip().lower() for value in excluded_creator_ids if str(value).strip()}
    for raw in source_result.rows:
        if _same_creator(seed_profile, raw):
            continue
        if str(raw.get("creator_id") or "").strip().lower() in excluded_ids:
            continue
        candidate = CreatorProfile.from_dict(raw)
        candidate.bio = " ".join(
            str(value or "")
            for value in (raw.get("account_type_reason"), raw.get("content_categories"))
        )
        detail = calculate_creator_similarity_detail(seed_profile, candidate)
        target_fit = raw.get("target_match_score")
        try:
            cooperation_fit = float(target_fit) if target_fit not in (None, "") else None
        except (TypeError, ValueError):
            cooperation_fit = None
        replacement_score = (
            detail["rank_score"] * 0.70 + cooperation_fit * 0.30
            if cooperation_fit is not None
            else detail["rank_score"]
        )
        row = dict(raw)
        row.update(
            {
                "seed_creator_id": seed_profile.creator_id,
                "seed_profile_url": seed_profile.profile_url,
                "similarity_score": detail["similarity_score"],
                "replacement_score": round(replacement_score, 2),
                "replacement_basis": (
                    "similarity_and_target_fit"
                    if cooperation_fit is not None
                    else "similarity_proxy_only"
                ),
                "similarity_confidence": detail["evidence_coverage"],
                "similarity_dimensions": detail["dimensions"],
                "similarity_reasons": "；".join(detail["reasons"]) or "仅有有限公开特征相似",
                "similarity_unknown_fields": "|".join(detail["unknown_dimensions"]),
                "discovery_mode": "seed_lookalike",
                "recommended_action": "review_similarity_evidence_before_outreach",
            }
        )
        ranked.append(row)
    ranked.sort(
        key=lambda row: (
            float(row.get("replacement_score") or 0),
            float(row.get("similarity_score") or 0),
            float(row.get("similarity_confidence") or 0),
        ),
        reverse=True,
    )
    ranked = ranked[: max(1, min(int(max_results), 100))]
    run_id = uuid.uuid4().hex
    warnings = list(source_result.warnings)
    if not ranked:
        warnings.append("No candidates remained after seed identity and evidence checks")

    seed_snapshot = {
        key: value
        for key, value in seed_profile.to_dict().items()
        if key
        in {
            "creator_id",
            "name",
            "handle",
            "platform",
            "profile_url",
            "followers",
            "market",
            "content_categories",
            "bio",
            "account_type",
            "account_type_confidence",
            "account_type_reason",
            "kol_eligibility",
            "source",
            "confidence",
            "observed_or_inferred",
        }
    }
    relation_record = {
        "schema_version": 1,
        "run_id": run_id,
        "source_run_id": source_result.run_id,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": seed_snapshot,
        "topics": topics,
        "target_platform": platform,
        "market": market or seed_profile.market or "Global",
        "excluded_creator_ids": sorted(excluded_ids),
        "results": [
            {
                key: row.get(key)
                for key in (
                    "creator_id",
                    "name",
                    "platform",
                    "profile_url",
                    "evidence_url",
                    "similarity_score",
                    "replacement_score",
                    "replacement_basis",
                    "similarity_confidence",
                    "similarity_dimensions",
                    "similarity_reasons",
                    "similarity_unknown_fields",
                )
            }
            for row in ranked
        ],
    }
    SimilaritySearchStore(data_root).save(relation_record)
    if persist_candidates and ranked:
        DataStore(data_root=Path(data_root)).upsert_discovery_candidates(
            ranked,
            source_query=f"seed_lookalike:{seed_profile.creator_id}",
            source_file="processed/similarity_search_runs.jsonl",
        )
    return LookalikeSearchResult(
        seed=seed_snapshot,
        rows=ranked,
        excluded_rows=source_result.excluded_rows,
        run_id=run_id,
        source_run_id=source_result.run_id,
        source_mode=source_result.source_mode,
        topics=topics,
        warnings=warnings,
        csv_path=source_result.csv_path,
        tsv_path=source_result.tsv_path,
    )

"""Evidence-aware creator similarity matching without external model costs."""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from influencer_marketing_system.shared.models import CreatorProfile


def jaccard_similarity(set_a: set, set_b: set) -> float:
    """Compute Jaccard similarity between two sets."""
    if not set_a and not set_b:
        return 0.0
    union = len(set_a | set_b)
    if union == 0:
        return 0.0
    return len(set_a & set_b) / union


def calculate_creator_similarity(
    profile_a: CreatorProfile,
    profile_b: CreatorProfile,
) -> float:
    """Calculate composite similarity between two creators.

    Returns a score 0.0-1.0.
    """
    return round(calculate_creator_similarity_detail(profile_a, profile_b)["similarity_score"] / 100, 4)


_DIMENSION_WEIGHTS = {
    "content_categories": 0.35,
    "bio_topics": 0.15,
    "platform": 0.15,
    "market": 0.15,
    "follower_scale": 0.20,
}
_TOKEN_STOPWORDS = {
    "about", "and", "are", "best", "creator", "for", "from", "official", "the",
    "this", "with", "you", "your",
}


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9][a-z0-9+-]{2,}", (value or "").lower())
        if token not in _TOKEN_STOPWORDS
    }


def _market_similarity(value_a: str, value_b: str) -> Optional[float]:
    market_a = (value_a or "").strip().lower()
    market_b = (value_b or "").strip().lower()
    if not market_a or not market_b:
        return None
    if market_a == market_b:
        return 100.0
    if market_a in market_b or market_b in market_a:
        return 65.0
    north_america = {"north america", "united states", "usa", "canada"}
    if market_a in north_america and market_b in north_america:
        return 70.0
    return 20.0


def _follower_similarity(value_a: Optional[int], value_b: Optional[int]) -> Optional[float]:
    if value_a is None or value_b is None:
        return None
    try:
        followers_a = max(1, int(value_a))
        followers_b = max(1, int(value_b))
    except (TypeError, ValueError):
        return None
    distance = abs(math.log10(followers_a) - math.log10(followers_b))
    return round(max(0.0, 100.0 - distance * 55.0), 2)


def calculate_creator_similarity_detail(
    profile_a: CreatorProfile,
    profile_b: CreatorProfile,
) -> Dict[str, Any]:
    """Return similarity, evidence coverage, dimension scores and explanations."""
    categories_a = {str(value).strip().lower() for value in profile_a.content_categories if str(value).strip()}
    categories_b = {str(value).strip().lower() for value in profile_b.content_categories if str(value).strip()}
    bio_a = _tokens(profile_a.bio)
    bio_b = _tokens(profile_b.bio)
    dimensions: Dict[str, Optional[float]] = {
        "content_categories": (
            round(jaccard_similarity(categories_a, categories_b) * 100, 2)
            if categories_a and categories_b
            else None
        ),
        "bio_topics": (
            round(jaccard_similarity(bio_a, bio_b) * 100, 2)
            if bio_a and bio_b
            else None
        ),
        "platform": (
            100.0
            if profile_a.platform and profile_b.platform and profile_a.platform == profile_b.platform
            else 35.0
            if profile_a.platform and profile_b.platform
            else None
        ),
        "market": _market_similarity(profile_a.market, profile_b.market),
        "follower_scale": _follower_similarity(profile_a.followers, profile_b.followers),
    }
    known_weight = sum(
        _DIMENSION_WEIGHTS[key]
        for key, value in dimensions.items()
        if value is not None
    )
    similarity_score = (
        sum(float(value) * _DIMENSION_WEIGHTS[key] for key, value in dimensions.items() if value is not None)
        / known_weight
        if known_weight
        else 0.0
    )
    coverage = known_weight / sum(_DIMENSION_WEIGHTS.values())
    rank_score = similarity_score * coverage
    reasons = [
        label
        for key, label in (
            ("content_categories", "内容主题相近"),
            ("bio_topics", "公开简介关键词相近"),
            ("platform", "同一平台"),
            ("market", "市场区域相近"),
            ("follower_scale", "粉丝规模相近"),
        )
        if dimensions.get(key) is not None and float(dimensions[key]) >= 65
    ]
    unknown = [key for key, value in dimensions.items() if value is None]
    return {
        "similarity_score": round(similarity_score, 2),
        "rank_score": round(rank_score, 2),
        "evidence_coverage": round(coverage, 2),
        "dimensions": dimensions,
        "reasons": reasons[:4],
        "unknown_dimensions": unknown,
    }


def find_similar_creators(
    target: CreatorProfile,
    candidates: List[CreatorProfile],
    top_n: int = 10,
    min_score: float = 0.2,
) -> List[Tuple[CreatorProfile, float]]:
    """Find top-N most similar creators to the target.

    Args:
        target: The reference creator to match against.
        candidates: Pool of candidates (excluding the target itself).
        top_n: Maximum number of results.
        min_score: Minimum similarity threshold.

    Returns:
        List of (creator, similarity_score) sorted by score descending.
    """
    scored = []
    for c in candidates:
        if c.creator_id == target.creator_id:
            continue
        detail = calculate_creator_similarity_detail(target, c)
        sim = detail["similarity_score"] / 100
        if sim >= min_score:
            scored.append((c, sim, detail["rank_score"]))

    scored.sort(key=lambda x: (-x[2], -x[1]))
    return [(creator, similarity) for creator, similarity, _ in scored[:top_n]]


def _get_tier(followers: Optional[int]) -> str:
    if followers is None:
        return "unknown"
    try:
        f = int(followers)
    except (TypeError, ValueError):
        f = 0
    if f < 10_000: return "nano"
    if f < 50_000: return "micro"
    if f < 200_000: return "mid"
    if f < 1_000_000: return "macro"
    return "mega"

"""Creator similarity matching algorithm.

Provides cosine similarity matching between creators based on:
- Content categories (Jaccard similarity)
- Platform and follower tier
- Market/region alignment
- Without requiring heavy NLP embedding (lightweight, no external deps)
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional, Tuple

from influencer_marketing_system.shared.models import CreatorProfile


def jaccard_similarity(set_a: set, set_b: set) -> float:
    """Compute Jaccard similarity between two sets."""
    if not set_a and not set_b:
        return 0.5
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
    score = 0.0

    # 1. Content category overlap (40%)
    cats_a = set(c.lower() for c in profile_a.content_categories)
    cats_b = set(c.lower() for c in profile_b.content_categories)
    cat_sim = jaccard_similarity(cats_a, cats_b)
    score += cat_sim * 0.40

    # 2. Platform match (20%)
    platform_score = 1.0 if profile_a.platform == profile_b.platform else 0.3
    score += platform_score * 0.20

    # 3. Market match (20%)
    market_a = (profile_a.market or "").lower()
    market_b = (profile_b.market or "").lower()
    if market_a and market_b:
        if market_a == market_b:
            market_score = 1.0
        elif market_a in market_b or market_b in market_a:
            market_score = 0.6
        else:
            market_score = 0.2
    else:
        market_score = 0.3
    score += market_score * 0.20

    # 4. Follower tier proximity (20%)
    tier_a = _get_tier(profile_a.followers)
    tier_b = _get_tier(profile_b.followers)
    tiers = ["nano", "micro", "mid", "macro", "mega"]
    if tier_a in tiers and tier_b in tiers:
        idx_a = tiers.index(tier_a)
        idx_b = tiers.index(tier_b)
        tier_sim = 1.0 - abs(idx_a - idx_b) / len(tiers)
    else:
        tier_sim = 0.5
    score += tier_sim * 0.20

    return round(score, 4)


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
        sim = calculate_creator_similarity(target, c)
        if sim >= min_score:
            scored.append((c, sim))

    scored.sort(key=lambda x: -x[1])
    return scored[:top_n]


def _get_tier(followers: Optional[int]) -> str:
    if followers is None:
        return "nano"
    try:
        f = int(followers)
    except (TypeError, ValueError):
        f = 0
    if f < 10_000: return "nano"
    if f < 50_000: return "micro"
    if f < 200_000: return "mid"
    if f < 1_000_000: return "macro"
    return "mega"

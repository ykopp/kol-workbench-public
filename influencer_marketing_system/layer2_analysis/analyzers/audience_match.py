"""Audience match analyzer for Layer 2.

Evaluates creator-audience-brand alignment:
- Content topic overlap with brand categories
- Market/language match
- "First recommendation effect" assessment
- Estimated audience demographics
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile


# Lumos brand audience interests (target profile)
LUMOS_AUDIENCE_INTERESTS = [
    "cycling", "bike", "commute", "urban", "safety", "tech",
    "ebike", "e-bike", "smart", "led", "helmet", "outdoor",
    "fitness", "family", "night ride", "city", "electric",
]

# Target markets
PRIMARY_MARKETS = ["North America", "Europe", "United Kingdom", "Australia"]
SECONDARY_MARKETS = ["Global", "Germany", "Netherlands", "France", "Canada"]


def analyze_audience_match(
    profile: CreatorProfile,
    existing_kol_pool: Optional[List[CreatorProfile]] = None,
) -> Dict[str, Any]:
    """Analyze audience match for a creator.

    Returns dict with: total_score (0-100), dimensions, overlap estimation, notes.
    """
    # 1. Content interest overlap (35%)
    if profile.content_categories:
        categories_text = " ".join(profile.content_categories).lower()
        interest_hits = sum(
            1 for kw in LUMOS_AUDIENCE_INTERESTS if kw in categories_text
        )
        interest_score = min(
            interest_hits / max(len(profile.content_categories), 1) * 100, 100
        )
    else:
        interest_score = 50

    # 2. Market/language match (25%)
    market = profile.market or ""
    if market in PRIMARY_MARKETS:
        market_score = 95
    elif market in SECONDARY_MARKETS:
        market_score = 70
    elif market:
        market_score = 40
    else:
        market_score = 30

    # 3. First recommendation effect (25%)
    first_rec_score = _calc_first_recommendation(profile, existing_kol_pool)

    # 4. Audience expansion potential (15%)
    expansion_score = _calc_expansion_potential(profile)

    total = round(
        interest_score * 0.35
        + market_score * 0.25
        + first_rec_score * 0.25
        + expansion_score * 0.15,
        2,
    )

    # Generate notes
    notes_parts = []
    if profile.content_categories:
        matched = [kw for kw in LUMOS_AUDIENCE_INTERESTS if kw in " ".join(profile.content_categories).lower()]
        if matched:
            notes_parts.append(f"兴趣匹配：{', '.join(matched[:5])}")
    if market:
        notes_parts.append(f"目标市场：{market}")

    is_first_rec = first_rec_score >= 70
    if is_first_rec:
        notes_parts.append("首次推荐效应强 — 净新增受众潜力大")

    return {
        "total_score": min(total, 100),
        "grade": _score_to_grade(total),
        "dimensions": {
            "interest_overlap": round(interest_score, 2),
            "market_match": round(market_score, 2),
            "first_recommendation": round(first_rec_score, 2),
            "expansion_potential": round(expansion_score, 2),
        },
        "interest_tags": (
            [kw for kw in LUMOS_AUDIENCE_INTERESTS if kw in " ".join(profile.content_categories or []).lower()]
            if profile.content_categories else []
        ),
        "is_first_recommendation": is_first_rec,
        "notes": "；".join(notes_parts) if notes_parts else "需更多数据评估",
    }


def _calc_first_recommendation(
    profile: CreatorProfile,
    existing_pool: Optional[List[CreatorProfile]] = None,
) -> float:
    """Calculate the 'first recommendation effect' score.

    Higher score = this creator reaches an audience not yet touched by existing KOLs.
    """
    # Already collaborated? Lower score
    if profile.is_brand_collab:
        return 20.0

    if profile.brand_relationship == "existing":
        return 30.0

    if profile.brand_relationship == "competitor_collab":
        return 75.0  # Good - brings competitor audience

    # No existing relationship
    if not existing_pool:
        return 80.0

    # Check content category uniqueness
    existing_categories = set()
    for ep in existing_pool:
        existing_categories.update(ep.content_categories)

    profile_cats = set(profile.content_categories)
    if profile_cats:
        overlap = len(profile_cats & existing_categories) / max(len(profile_cats), 1)
        if overlap < 0.3:
            return 90.0
        return max(60.0, 90 - overlap * 40)

    return 70.0


def _calc_expansion_potential(profile: CreatorProfile) -> float:
    """Calculate audience expansion potential."""
    score = 50.0

    # Cross-category content = higher expansion potential
    if profile.content_categories:
        if len(profile.content_categories) >= 3:
            score += 25
        elif len(profile.content_categories) >= 2:
            score += 15

    # Non-cycling adjacent content? Higher expansion
    biking_kw = {"cycling", "bike", "commute", "e-bike", "ebike"}
    content_set = set(c.lower() for c in profile.content_categories)
    if content_set - biking_kw:
        score += 20  # Content reaches beyond pure cycling audience

    return min(score, 100)


def _score_to_grade(score: float) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 55:
        return "C"
    return "D"

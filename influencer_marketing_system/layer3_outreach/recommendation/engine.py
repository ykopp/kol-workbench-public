"""Multi-recall recommendation engine for Layer 3.

Implements 3 recall channels:
1. Category recall: Same category/niche creators
2. Scenario recall: Cross-domain creators for new audiences
3. Similarity recall: Jaccard-based nearest neighbors

Final fusion: Weighted merge + cooperation score ranking
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional, Tuple

from influencer_marketing_system.shared.models import CreatorProfile

from influencer_marketing_system.layer3_outreach.recommendation.scoring import calculate_cooperation_score
from influencer_marketing_system.layer3_outreach.recommendation.similarity import find_similar_creators
from influencer_marketing_system.layer3_outreach.pool_manager.recommendation_writer import generate_recommendation_reason
from influencer_marketing_system.layer3_outreach.pool_manager.dedup import deduplicate


# Category search keywords mapped to Lumos use cases
CATEGORY_KEYWORDS = {
    "cycling_review": ["helmet review", "bike gear", "cycling equipment", "road bike gear"],
    "ebike": ["ebike review", "e-bike", "electric bike accessories", "micromobility"],
    "urban_commute": ["bike commute", "urban cycling", "city riding", "commuter gear"],
    "safety": ["bike safety", "helmet safety", "cycling safety gear", "night ride safety"],
    "technology": ["smart helmet", "tech review", "wearable tech", "cycling tech"],
}

# Scenario keywords for cross-domain discovery
SCENARIO_KEYWORDS = {
    "tech_edc": ["EDC tech", "everyday carry", "tech gadgets", "daily essentials"],
    "family": ["family cycling", "kids bike", "family outdoor", "parenting gear"],
    "sustainable": ["car free", "sustainable transport", "green commute", "bike life"],
    "lifestyle": ["cycling lifestyle", "bike culture", "urban explorer", "active living"],
}


def _classify_creator_category(profile: CreatorProfile) -> str:
    """Assign a creator to a primary category based on content."""
    cats = " ".join(profile.content_categories or []).lower()
    if any(k in cats for k in ["ebike", "e-bike", "electric"]):
        return "ebike"
    if any(k in cats for k in ["commute", "urban", "city"]):
        return "urban_commute"
    if any(k in cats for k in ["safety", "mips", "safe"]):
        return "safety"
    if any(k in cats for k in ["tech", "review", "gadget"]):
        return "technology"
    return "cycling_review"


class RecommendationEngine:
    """Multi-recall recommendation engine."""

    def __init__(self):
        pass

    def recommend(
        self,
        profiles: List[CreatorProfile],
        analysis_data: Optional[Dict[str, Dict[str, Any]]] = None,
        top_n: int = 20,
    ) -> List[Dict[str, Any]]:
        """Generate ranked recommendations.

        Args:
            profiles: All available creator profiles.
            analysis_data: Optional L2 analysis results keyed by creator_id.
            top_n: Number of recommendations to return.

        Returns:
            List of recommendation dicts with scoring and reasoning.
        """
        if not profiles:
            return []

        if analysis_data is None:
            analysis_data = {}

        # 1. Dedup
        unique_profiles, removed = deduplicate(
            profiles,
            strict=True,
            preferred_creator_ids=set(analysis_data),
        )
        if removed:
            print(f"[L3] Removed {len(removed)} duplicates")

        # 2. Score all profiles
        scored = []
        for p in unique_profiles:
            analysis = analysis_data.get(p.creator_id, {})
            score_data = calculate_cooperation_score(p, analysis)
            reason = generate_recommendation_reason(p, score_data, language="zh")
            scored.append({
                "creator_id": p.creator_id,
                "name": p.name,
                "platform": p.platform,
                "profile_url": p.profile_url,
                "followers": p.followers,
                "market": p.market,
                "cooperation_score": score_data["total_score"],
                "recency_score": score_data["dimensions"]["recency"],
                "frequency_score": score_data["dimensions"]["frequency"],
                "brand_fit_score": score_data["dimensions"]["brand_fit"],
                "estimated_roi_score": score_data["dimensions"]["estimated_roi"],
                "objective_scores": score_data["objective_scores"],
                "recommended_objective": score_data["recommended_objective"],
                "scoring_confidence": score_data["scoring_confidence"],
                "priority": score_data["priority"],
                "recommendation_reason": reason,
                "suggested_collab_type": score_data["suggested_collab_type"],
                "suggested_product": score_data["suggested_product"],
                "estimated_budget_usd": score_data["estimated_budget_usd"],
                "budget_range_usd": score_data["budget_range_usd"],
                "contact_method": "YouTube DM" if p.platform == "youtube" else "平台私信",
                "evidence_links": score_data["evidence_links"],
                "data_quality_notes": score_data["data_quality_notes"],
                "campaign_objective": score_data["recommended_objective"],
                "next_action": "validate evidence and contact" if score_data["priority"] in ("P0", "P1") else "hold for batch review",
                "outreach_status": "candidate",
                "score_detail": score_data,
            })

        # 3. Sort and return top-N
        scored.sort(key=lambda r: r["cooperation_score"], reverse=True)
        return scored[:top_n]

    def find_similar(
        self,
        target_profile: CreatorProfile,
        candidates: List[CreatorProfile],
        top_n: int = 5,
    ) -> List[Dict[str, Any]]:
        """Find creators similar to a target profile."""
        similar = find_similar_creators(target_profile, candidates, top_n=top_n)

        results = []
        for creator, sim_score in similar:
            score_data = calculate_cooperation_score(creator)
            results.append({
                "creator_id": creator.creator_id,
                "name": creator.name,
                "platform": creator.platform,
                "similarity_score": round(sim_score * 100, 1),
                "cooperation_score": score_data["total_score"],
                "recommendation_reason": generate_recommendation_reason(creator, score_data),
            })

        return results

    def recommend_by_dimension(
        self,
        profiles: List[CreatorProfile],
        dimension: str = "spread",  # spread / conversion / engagement / comprehensive
        top_n: int = 10,
    ) -> List[Dict[str, Any]]:
        """Recommend creators optimized for a specific dimension."""
        recommendations = self.recommend(profiles, top_n=len(profiles))

        if dimension == "spread":
            # Optimize for reach
            recommendations.sort(
                key=lambda r: (r.get("followers", 0) or 0), reverse=True
            )
        elif dimension == "engagement":
            # Optimize for engagement
            recommendations.sort(
                key=lambda r: r["brand_fit_score"], reverse=True
            )
        elif dimension == "conversion":
            # Optimize for ROI
            recommendations.sort(
                key=lambda r: r["estimated_roi_score"], reverse=True
            )
        # "comprehensive" keeps default sorting

        return recommendations[:top_n]

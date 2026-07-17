"""Multi-dimensional screening and filtering engine.

Implements the KOL Skills Assessment Framework v2.0 and provides
composable filter conditions for creator profiling.
"""


from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import CreatorProfile, ScoringConfig
from influencer_marketing_system.shared.utils import (
    get_follower_coefficient,
    get_follower_tier,
)


@dataclass
class FilterCondition:
    """A single filter condition for creator screening."""

    field: str
    operator: str  # "gte", "lte", "eq", "in", "contains"
    value: Any
    label: str = ""

    def matches(self, value: Any) -> bool:
        if value is None:
            return True  # Keep unknown data, don't filter out
        try:
            if self.operator == "gte":
                return value >= self.value
            if self.operator == "lte":
                return value <= self.value
        except TypeError:
            return True  # Type mismatch — keep
        if self.operator == "eq":
            return value == self.value
        if self.operator == "in":
            return value in self.value
        if self.operator == "contains":
            return self.value in str(value)
        return True


@dataclass
class FilterSet:
    """A set of filter conditions combined with AND logic."""

    conditions: List[FilterCondition] = field(default_factory=list)

    def matches(self, profile: CreatorProfile) -> bool:
        for cond in self.conditions:
            value = getattr(profile, cond.field, None)
            if not cond.matches(value):
                return False
        return True

    def add(self, field: str, operator: str, value: Any, label: str = "") -> "FilterSet":
        self.conditions.append(FilterCondition(field, operator, value, label))
        return self


class ScreeningEngine:
    """Main screening engine with configurable filters and scoring.

    Supports:
    - Multi-dimensional filter conditions
    - Skill Score calculation (v2.0)
    - Profile ranking and sorting
    """

    def __init__(self, scoring_config: Optional[ScoringConfig] = None):
        self.config = scoring_config or ScoringConfig()
        self.filters: FilterSet = FilterSet()

    def add_filter(self, field: str, operator: str, value: Any, label: str = "") -> "ScreeningEngine":
        """Add a filter condition."""
        self.filters.add(field, operator, value, label)
        return self

    def clear_filters(self) -> None:
        """Clear all current filters."""
        self.filters = FilterSet()

    def screen(self, profiles: List[CreatorProfile]) -> List[CreatorProfile]:
        """Apply current filters and return matching profiles."""
        return [p for p in profiles if self.filters.matches(p)]

    def calculate_skill_score(
        self,
        profile: CreatorProfile,
        avg_engagement_rate: Optional[float] = None,
        avg_views: Optional[int] = None,
        audience_match_pct: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Calculate composite Skill Score for a creator.

        Uses weights from ScoringConfig.
        """
        scores = {}

        # Content creation (proxied by follower count and has categories)
        content_score = min(profile.followers or 0, 500_000) / 500_000 * 100 if profile.followers else 0
        if profile.content_categories:
            content_score = min(content_score + 15, 100)
        scores["content_creation"] = round(content_score, 2)

        # Data performance (engagement rate)
        if avg_engagement_rate is not None:
            scores["data_performance"] = round(min(avg_engagement_rate * 2, 100), 2)
        elif profile.followers and avg_views:
            scores["data_performance"] = round(min((avg_views / profile.followers) * 100, 100), 2)
        else:
            scores["data_performance"] = 50.0

        # Audience match
        scores["audience_match"] = round(audience_match_pct or 60.0, 2)

        # Brand fit (proxied by existing collab relationship)
        scores["brand_fit"] = 75.0 if profile.is_brand_collab else 60.0
        if profile.brand_relationship == "existing":
            scores["brand_fit"] = 85.0

        # Cross-cultural (proxied by market)
        scores["cross_cultural"] = 70.0 if profile.market in ("Global", "Europe", "North America") else 50.0

        # Weighted composite
        weighted = (
            scores["content_creation"] * self.config.content_creation_weight
            + scores["data_performance"] * self.config.data_performance_weight
            + scores["audience_match"] * self.config.audience_match_weight
            + scores["brand_fit"] * self.config.brand_fit_weight
            + scores["cross_cultural"] * self.config.cross_cultural_weight
        )

        # Apply follower coefficient
        coefficient = get_follower_coefficient(profile.followers)
        final_score = round(weighted * coefficient / 1.0, 2)  # Normalized

        # Determine grade
        grade = "D"
        for grade_key in ("S", "A", "B", "C"):
            if final_score >= self.config.grade_thresholds[grade_key]:
                grade = grade_key
                break

        return {
            "skill_score": min(final_score, 100),
            "grade": grade,
            "dimension_scores": scores,
            "coefficient": coefficient,
        }

    def rank(
        self,
        profiles: List[CreatorProfile],
        metrics_map: Optional[Dict[str, float]] = None,
    ) -> List[Dict[str, Any]]:
        """Rank profiles by composite Skill Score.

        Args:
            profiles: List of creator profiles.
            metrics_map: Optional dict mapping creator_id -> engagement_rate.

        Returns:
            Ranked list with scores attached.
        """
        results = []
        for p in profiles:
            er = metrics_map.get(p.creator_id) if metrics_map else None
            score_data = self.calculate_skill_score(p, avg_engagement_rate=er)
            score_data["creator_id"] = p.creator_id
            score_data["name"] = p.name
            score_data["platform"] = p.platform
            score_data["followers"] = p.followers
            results.append(score_data)

        results.sort(key=lambda r: r["skill_score"], reverse=True)
        return results


def create_default_filter_set() -> FilterSet:
    """Create a default filter set for smart cycling helmet KOLs."""
    return (
        FilterSet()
        .add("followers", "gte", 100, "粉丝量≥100")
        .add("platform", "in", ["youtube", "instagram", "tiktok"], "平台: YT/IG/TT")
    )

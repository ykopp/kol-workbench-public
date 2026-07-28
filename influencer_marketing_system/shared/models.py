"""Core data models for the Influencer Marketing System.

All dataclasses are JSON-serializable and designed to be the canonical
representation exchanged between layers via TSV/JSON files.
"""


import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class CreatorProfile:
    """Core influencer/creator profile."""

    creator_id: str = ""
    name: str = ""
    handle: str = ""  # e.g. @channelname
    platform: str = ""  # youtube / instagram / tiktok
    profile_url: str = ""
    followers: Optional[int] = None
    total_posts: Optional[int] = None
    market: str = ""  # e.g. "North America", "Europe", "Global"
    content_categories: List[str] = field(default_factory=list)
    bio: str = ""
    contact_info: str = ""
    is_brand_collab: bool = False
    brand_relationship: str = ""  # "existing", "competitor_collab", "none"
    collab_brand_list: List[str] = field(default_factory=list)

    # Account identity classification
    account_type: str = "unknown"  # creator / ibd_retailer / brand / media_publisher / organization / unknown
    account_type_confidence: float = 0.0
    account_type_reason: str = ""
    kol_eligibility: str = "needs_review"  # eligible / needs_review / excluded

    # Data metadata
    collected_at: str = ""
    source: str = ""
    confidence: float = 0.0
    observed_or_inferred: str = "Observed"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["content_categories"] = "|".join(self.content_categories)
        d["collab_brand_list"] = "|".join(self.collab_brand_list)
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CreatorProfile":
        data = dict(data)
        cats = data.get("content_categories", "")
        data["content_categories"] = (
            [c.strip() for c in cats.split("|") if c.strip()]
            if isinstance(cats, str)
            else cats
        )
        brands = data.get("collab_brand_list", "")
        data["collab_brand_list"] = (
            [b.strip() for b in brands.split("|") if b.strip()]
            if isinstance(brands, str)
            else brands
        )
        for int_field in ("followers", "total_posts"):
            value = data.get(int_field)
            if value in ("", None):
                data[int_field] = None
            elif not isinstance(value, int):
                try:
                    data[int_field] = int(float(str(value).replace(",", "")))
                except ValueError:
                    data[int_field] = None
        bool_value = data.get("is_brand_collab")
        if isinstance(bool_value, str):
            data["is_brand_collab"] = bool_value.strip().lower() in {"true", "1", "yes", "y"}
        for float_field in ("confidence", "account_type_confidence"):
            value = data.get(float_field)
            if value not in ("", None) and not isinstance(value, float):
                try:
                    data[float_field] = float(value)
                except ValueError:
                    data[float_field] = 0.0
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ContentMetric:
    """Metrics for a single piece of creator content."""

    content_id: str = ""
    creator_id: str = ""
    title: str = ""
    url: str = ""
    platform: str = ""
    content_type: str = ""  # review / unboxing / comparison / lifestyle / tutorial
    published_at: str = ""  # ISO date
    views: Optional[int] = None
    likes: Optional[int] = None
    comments: Optional[int] = None
    shares: Optional[int] = None
    engagement_rate: Optional[float] = None  # likes/views * 100

    # Enriched
    video_duration_sec: Optional[int] = None
    hashtags: List[str] = field(default_factory=list)
    mentioned_brands: List[str] = field(default_factory=list)

    collected_at: str = ""
    confidence: float = 0.0
    source_file: str = ""
    data_quality_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AnalysisResult:
    """Result of Layer 2 analysis for a single creator."""

    creator_id: str = ""
    analyzed_at: str = ""

    # Quality
    content_quality_score: float = 0.0  # 0-100
    content_quality_notes: str = ""

    # Audience
    audience_match_score: float = 0.0  # 0-100
    audience_overlap_pct: Optional[float] = None
    audience_match_notes: str = ""

    # Spread
    spread_effect_score: float = 0.0  # 0-100
    avg_views: Optional[int] = None
    avg_engagement_rate: Optional[float] = None
    view_trend: str = ""  # "rising" / "stable" / "declining"
    spread_notes: str = ""

    # Competitor context
    competitor_positioning: str = ""
    competitor_kol_layer: str = ""  # A / B / C
    share_of_voice_pct: Optional[float] = None

    # Brand fit
    brand_fit_score: float = 0.0  # 0-100
    cooperation_potential: str = ""  # "high" / "medium" / "low"
    recommended_collab_type: str = ""


@dataclass
class OutreachCandidate:
    """Layer 3 outreach candidate with recommendation."""

    creator_id: str = ""
    name: str = ""
    platform: str = ""
    profile_url: str = ""

    # Scores
    cooperation_score: float = 0.0  # 0-100 composite
    recency_score: float = 0.0
    frequency_score: float = 0.0
    brand_fit_score: float = 0.0
    estimated_roi_score: float = 0.0
    objective_scores: Dict[str, float] = field(default_factory=dict)
    recommended_objective: str = ""
    scoring_confidence: float = 0.0

    # Recommendation
    priority: str = ""  # P0 / P1 / P2 / reserve
    recommendation_reason: str = ""
    suggested_collab_type: str = ""  # "paid_review" / "product_seeding" / "ambassador"
    suggested_product: str = ""
    estimated_budget_usd: Optional[int] = None
    budget_range_usd: str = ""
    contact_method: str = ""
    evidence_links: List[str] = field(default_factory=list)
    data_quality_notes: str = ""

    # Status
    outreach_status: str = "candidate"  # candidate / contacted / negotiating / active / completed / declined
    campaign_name: str = ""
    campaign_objective: str = ""
    owner: str = ""
    next_action: str = ""
    quoted_price_usd: Optional[int] = None
    review_metrics: str = ""
    notes: str = ""
    updated_at: str = ""


@dataclass
class CollaborationReview:
    """Structured outcome review for one completed creator collaboration."""

    review_id: str = ""
    creator_id: str = ""
    creator_name: str = ""
    platform: str = ""
    profile_url: str = ""
    campaign_name: str = ""
    campaign_objective: str = ""
    product: str = ""
    market: str = ""
    collaboration_type: str = ""
    completed_at: str = ""
    cost_usd: Optional[float] = None
    primary_metric_name: str = ""
    primary_metric_actual: Optional[float] = None
    primary_metric_target: Optional[float] = None
    cost_per_result_actual: Optional[float] = None
    cost_per_result_target: Optional[float] = None
    content_quality_score: Optional[float] = None
    execution_score: Optional[float] = None
    brand_fit_score: Optional[float] = None
    compliance_risk: bool = False
    evidence_links: List[str] = field(default_factory=list)
    notes: str = ""
    reviewer: str = ""
    reviewed_at: str = ""


@dataclass
class QualityPoolMember:
    """Aggregated, evidence-aware quality-pool membership for a creator segment."""

    creator_id: str = ""
    creator_name: str = ""
    platform: str = ""
    profile_url: str = ""
    segment_key: str = ""
    campaign_objective: str = ""
    product: str = ""
    market: str = ""
    quality_score: Optional[float] = None
    evidence_confidence: float = 0.0
    collaboration_count: int = 0
    grade: str = "observe"  # proven / promising / observe / excluded
    component_scores: Dict[str, Optional[float]] = field(default_factory=dict)
    evidence_links: List[str] = field(default_factory=list)
    last_collaboration_at: str = ""
    cooldown_until: str = ""
    exclusion_reason: str = ""
    updated_at: str = ""


@dataclass
class BrandConfig:
    """Brand configuration from brands.yaml."""

    entity_id: str = ""
    brand: str = ""
    role: str = ""  # "lumos_baseline" / "competitor"
    competitor_type: str = ""  # "core" / "traditional"
    primary_region: str = "Global"
    notes: str = ""
    website: str = ""
    youtube: str = ""
    tiktok: str = ""
    instagram: str = ""

    # Search configuration
    keywords: List[str] = field(default_factory=list)
    competitor_brands: List[str] = field(default_factory=list)


@dataclass
class PlatformConfig:
    """Platform configuration from platforms.yaml."""

    key: str = ""
    name: str = ""
    base_url: str = ""
    content_url_pattern: str = ""
    enabled: bool = True
    rate_limit_rps: float = 1.0
    requires_browser: bool = False
    requires_auth: bool = False


@dataclass
class ScoringConfig:
    """Scoring weights configuration from scoring.yaml."""

    # Skill Score weights
    content_creation_weight: float = 0.30
    data_performance_weight: float = 0.25
    audience_match_weight: float = 0.15
    brand_fit_weight: float = 0.15
    cross_cultural_weight: float = 0.15

    # Influence coefficient by follower tier
    follower_coefficients: Dict[str, float] = field(default_factory=lambda: {
        "nano": 0.5,        # < 10K
        "micro": 0.7,       # 10K-50K
        "mid": 0.9,         # 50K-200K
        "macro": 1.1,       # 200K-1M
        "mega": 1.3,        # 1M+
    })

    # Grade thresholds
    grade_thresholds: Dict[str, int] = field(default_factory=lambda: {
        "S": 85,
        "A": 70,
        "B": 55,
        "C": 40,
    })

    # RFM scoring weights
    rfm_weights: Dict[str, float] = field(default_factory=lambda: {
        "recency": 0.25,
        "frequency": 0.20,
        "brand_fit": 0.30,
        "estimated_roi": 0.25,
    })

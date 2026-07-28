"""Goal-aware cooperation scoring for Lumos influencer outreach."""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import CreatorProfile


COST_PROXY = {
    "youtube": {"nano": 200, "micro": 800, "mid": 2500, "macro": 8000, "mega": 25000},
    "instagram": {"nano": 100, "micro": 400, "mid": 1500, "macro": 5000, "mega": 15000},
    "tiktok": {"nano": 50, "micro": 300, "mid": 1200, "macro": 4000, "mega": 12000},
}

OBJECTIVE_LABELS = {
    "awareness": "曝光破圈",
    "review_authority": "评测背书",
    "conversion": "转化带货",
    "competitor_audience": "竞品受众截流",
}


def get_follower_tier(followers: Optional[int]) -> str:
    if followers is None:
        return "unknown"
    try:
        f = int(followers)
    except (TypeError, ValueError):
        return "unknown"
    if f < 10_000:
        return "nano"
    if f < 50_000:
        return "micro"
    if f < 200_000:
        return "mid"
    if f < 1_000_000:
        return "macro"
    return "mega"


def calculate_cooperation_score(
    profile: CreatorProfile,
    analysis_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Calculate Lumos cooperation potential with goal-specific scores."""
    analysis = analysis_data or {}
    tier = get_follower_tier(profile.followers)
    has_l2_signal = _has_l2_signal(analysis)

    recency_score, recency_status = _calc_recency(analysis)
    frequency_score = _calc_frequency(profile, analysis)
    brand_fit_score = _calc_brand_fit(analysis)
    roi_score = _calc_estimated_roi(profile, analysis, tier)
    spread_score = _num(analysis, "content_spread_score", "content_spread")
    quality_score = _num(analysis, "content_quality_score", "content_quality")
    audience_score = _num(analysis, "audience_match_score", "audience_match")
    confidence = _calc_confidence(analysis, recency_status)

    objective_scores = {
        "awareness": round(spread_score * 0.55 + audience_score * 0.25 + recency_score * 0.20, 2),
        "review_authority": round(quality_score * 0.50 + brand_fit_score * 0.25 + frequency_score * 0.25, 2),
        "conversion": round(roi_score * 0.45 + brand_fit_score * 0.30 + quality_score * 0.25, 2),
        "competitor_audience": round(
            audience_score * 0.35
            + spread_score * 0.25
            + _competitor_signal(profile) * 0.25
            + quality_score * 0.15,
            2,
        ),
    }
    recommended_objective = max(objective_scores, key=objective_scores.get)
    objective_score = objective_scores[recommended_objective]

    total = round(
        recency_score * 0.15
        + frequency_score * 0.15
        + brand_fit_score * 0.25
        + roi_score * 0.25
        + objective_score * 0.20,
        2,
    )
    total = round(total * (0.85 + confidence * 0.15), 2)

    evidence = _evidence(analysis)
    has_content_evidence = _has_content_evidence(evidence)
    has_performance_evidence = _has_performance_evidence(evidence)
    missing_content_evidence = not has_content_evidence
    missing_performance_evidence = not has_performance_evidence
    if not has_l2_signal:
        confidence = min(confidence, 0.25)
    elif missing_performance_evidence:
        confidence = min(confidence, 0.45)
    data_quality_notes = _data_quality_notes(
        analysis,
        recency_status,
        missing_l2_analysis=not has_l2_signal,
        missing_content_evidence=missing_content_evidence,
        missing_performance_evidence=missing_performance_evidence,
    )
    manual_review = _requires_manual_review(
        evidence,
        follower_tier=tier,
        missing_l2_analysis=not has_l2_signal,
    )
    if manual_review:
        total = min(total, 39.0)
        confidence = min(confidence, 0.35)
        review_notes = ["needs_manual_review"]
        if profile.followers is None:
            review_notes.append("missing_followers")
        if missing_content_evidence:
            review_notes.append("missing_content_evidence")
        if missing_performance_evidence:
            review_notes.append("missing_performance_evidence")
        if not has_l2_signal:
            review_notes.append("missing_l2_analysis")
        data_quality_notes = _append_quality_notes(
            data_quality_notes,
            review_notes,
        )

    priority, collab_type, product = _determine_strategy(
        profile,
        total,
        tier,
        recommended_objective,
        manual_review=manual_review,
    )
    budget, budget_range = _estimate_budget(
        profile,
        analysis,
        tier,
        confidence,
        manual_review=manual_review,
    )

    return {
        "total_score": min(total, 100),
        "grade": _score_to_grade(total),
        "dimensions": {
            "recency": round(recency_score, 2),
            "frequency": round(frequency_score, 2),
            "brand_fit": round(brand_fit_score, 2),
            "estimated_roi": round(roi_score, 2),
        },
        "objective_scores": objective_scores,
        "recommended_objective": recommended_objective,
        "recommended_objective_label": OBJECTIVE_LABELS[recommended_objective],
        "priority": priority,
        "review_status": "Needs Review" if manual_review else "Ready",
        "suggested_collab_type": collab_type,
        "suggested_product": product,
        "estimated_budget_usd": budget,
        "budget_range_usd": budget_range,
        "budget_factors": {
            "avg_views": _avg_views(analysis) or 0,
            "content_type_multiplier": _content_type_multiplier(profile, analysis),
            "confidence": confidence,
            "tier": tier,
        },
        "follower_tier": tier,
        "scoring_confidence": confidence,
        "recency_status": recency_status,
        "evidence": evidence,
        "evidence_links": [item.get("url", "") for item in evidence if item.get("url")],
        "data_quality_notes": data_quality_notes,
        "score_explanation": _score_explanation(
            brand_fit_score,
            spread_score,
            roi_score,
            confidence,
            has_performance_evidence,
        ),
        "notes": _generate_notes(profile, recommended_objective, priority, collab_type, data_quality_notes),
    }


def _num(analysis: Dict[str, Any], flat_key: str, detail_key: str) -> float:
    value = analysis.get(flat_key)
    if isinstance(value, (int, float)):
        return float(value)
    detail = analysis.get(detail_key, {})
    if isinstance(detail, dict):
        return float(detail.get("total_score", 50) or 0)
    if isinstance(detail, (int, float)):
        return float(detail)
    return 50.0


def _has_l2_signal(analysis: Dict[str, Any]) -> bool:
    if not analysis:
        return False
    score_keys = ("content_quality_score", "content_spread_score", "audience_match_score", "composite_score")
    if any(isinstance(analysis.get(key), (int, float)) for key in score_keys):
        return True
    if _evidence(analysis):
        return True
    detail = analysis.get("score_detail", {})
    if isinstance(detail, dict):
        if isinstance(detail.get("content_count"), int):
            return True
        if detail.get("evidence"):
            return True
    for detail_key in ("content_quality", "content_spread", "audience_match"):
        detail_value = analysis.get(detail_key)
        if isinstance(detail_value, dict) and detail_value:
            return True
        if isinstance(detail_value, (int, float)):
            return True
    return False


def _calc_recency(analysis: Dict[str, Any]) -> Tuple[float, str]:
    dates = []
    for item in _evidence(analysis):
        parsed = _parse_date(item.get("published_at", ""))
        if parsed:
            dates.append(parsed)
    if not dates:
        return 35.0, "unknown_recency"

    latest = max(dates)
    age_days = (datetime.now(timezone.utc) - latest).days
    if age_days <= 30:
        return 100.0, "known_recent"
    if age_days <= 90:
        return 70.0, "known_active"
    if age_days <= 180:
        return 45.0, "known_stale"
    return 20.0, "known_old"


def _parse_date(value: str) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _calc_frequency(profile: CreatorProfile, analysis: Dict[str, Any]) -> float:
    score = 45.0
    content_count = analysis.get("score_detail", {}).get("content_count")
    if isinstance(content_count, int):
        score = min(45 + content_count * 7, 80)

    if profile.total_posts:
        try:
            total_posts = int(profile.total_posts)
        except (TypeError, ValueError):
            total_posts = 0
        if total_posts > 500:
            score = max(score, 90)
        elif total_posts > 200:
            score = max(score, 80)
        elif total_posts > 100:
            score = max(score, 70)

    if profile.content_categories:
        score += min(len(profile.content_categories), 4) * 3
    return min(score, 100)


def _calc_brand_fit(analysis: Dict[str, Any]) -> float:
    audience = _num(analysis, "audience_match_score", "audience_match")
    quality = _num(analysis, "content_quality_score", "content_quality")
    return round(audience * 0.60 + quality * 0.40, 2)


def _calc_estimated_roi(profile: CreatorProfile, analysis: Dict[str, Any], tier: str) -> float:
    spread = _num(analysis, "content_spread_score", "content_spread")
    confidence = _calc_confidence(analysis, "known")
    platform_costs = COST_PROXY.get(profile.platform, COST_PROXY["youtube"])
    cost = platform_costs.get(tier, 500)

    avg_views = _avg_views(analysis)
    if avg_views and cost:
        views_per_dollar = avg_views / cost
        if views_per_dollar >= 20:
            boost = 20
        elif views_per_dollar >= 8:
            boost = 10
        else:
            boost = 0
    else:
        boost = 0
    return min(spread + boost, 100) * (0.85 + confidence * 0.15)


def _avg_views(analysis: Dict[str, Any]) -> Optional[float]:
    views = [item.get("views") for item in _evidence(analysis) if item.get("views")]
    if not views:
        return None
    return sum(views) / len(views)


def _content_type_multiplier(profile: CreatorProfile, analysis: Dict[str, Any]) -> float:
    """Conservative budget adjustment based on commercial content intent."""
    texts: list[str] = []
    for item in _evidence(analysis):
        texts.append(str(item.get("content_type", "")))
        texts.append(str(item.get("title", "")))
    texts.extend(profile.content_categories or [])
    combined = " ".join(texts).lower()

    if any(term in combined for term in ["review", "评测", "comparison", "compare", "对比"]):
        return 1.15
    if any(term in combined for term in ["tutorial", "how to", "guide", "buyer", "指南"]):
        return 1.08
    if any(term in combined for term in ["lifestyle", "commute", "urban", "city", "通勤"]):
        return 1.0
    if any(term in combined for term in ["other", "misc", "unknown", "其他"]):
        return 0.9
    return 0.95


def _competitor_signal(profile: CreatorProfile) -> float:
    if profile.brand_relationship == "competitor_collab":
        return 90.0
    brands = " ".join(profile.collab_brand_list or []).lower()
    if any(brand in brands for brand in ["unit", "livall", "sena", "thousand"]):
        return 75.0
    return 45.0


def _calc_confidence(analysis: Dict[str, Any], recency_status: str) -> float:
    raw_confidence = analysis.get("scoring_confidence", 0.5)
    confidence = float(0.5 if raw_confidence is None else raw_confidence)
    if recency_status == "unknown_recency":
        confidence -= 0.15
    flags = analysis.get("data_quality_flags") or []
    confidence -= min(len(flags) * 0.04, 0.20)
    return round(max(0.1, min(confidence, 1.0)), 2)


def _evidence(analysis: Dict[str, Any]) -> List[Dict[str, Any]]:
    detail = analysis.get("score_detail", {})
    if isinstance(detail, dict) and isinstance(detail.get("evidence"), list):
        return detail["evidence"][:3]
    evidence = analysis.get("evidence", [])
    return evidence[:3] if isinstance(evidence, list) else []


def _has_content_evidence(evidence: List[Dict[str, Any]]) -> bool:
    """Return whether at least one content row has a usable public URL."""
    return any(isinstance(item, dict) and str(item.get("url", "")).strip() for item in evidence)


def _has_performance_evidence(evidence: List[Dict[str, Any]]) -> bool:
    """Require a public content URL plus an observed numeric performance metric."""
    metric_fields = ("views", "likes", "comments", "shares", "engagement_rate")
    return any(
        isinstance(item, dict)
        and str(item.get("url", "")).strip()
        and any(
            isinstance(item.get(field), (int, float)) and not isinstance(item.get(field), bool)
            for field in metric_fields
        )
        for item in evidence
    )


def _score_explanation(
    brand_fit_score: float,
    spread_score: float,
    roi_score: float,
    confidence: float,
    has_performance_evidence: bool,
) -> Dict[str, Any]:
    """Keep profile fit separate from observed performance in recommendation JSON."""
    return {
        "profile_fit": {
            "score": round(brand_fit_score, 2),
            "basis": "audience and content-quality fit signals",
        },
        "evidence_backed_performance": {
            "status": "evidence_backed" if has_performance_evidence else "unknown",
            "spread_score": round(spread_score, 2) if has_performance_evidence else None,
            "estimated_roi_score": round(roi_score, 2) if has_performance_evidence else None,
            "confidence": confidence,
        },
    }


def _data_quality_notes(
    analysis: Dict[str, Any],
    recency_status: str,
    *,
    missing_l2_analysis: bool = False,
    missing_content_evidence: bool = False,
    missing_performance_evidence: bool = False,
) -> str:
    flags = list(analysis.get("data_quality_flags") or [])
    if recency_status == "unknown_recency":
        flags.append("unknown_recency")
    if missing_l2_analysis:
        flags.append("missing_l2_analysis")
    if missing_content_evidence:
        flags.append("missing_content_evidence")
    if missing_performance_evidence:
        flags.append("missing_performance_evidence")
    return ", ".join(sorted(set(flags)))


def _requires_manual_review(
    evidence: List[Dict[str, Any]],
    *,
    follower_tier: str,
    missing_l2_analysis: bool = False,
) -> bool:
    if missing_l2_analysis:
        return True
    if follower_tier == "unknown":
        return True
    return not _has_performance_evidence(evidence)


def _append_quality_notes(existing: str, notes: List[str]) -> str:
    values = [item.strip() for item in existing.split(",") if item.strip()] if existing else []
    values.extend(notes)
    return ", ".join(sorted(set(values)))


def _determine_strategy(
    profile: CreatorProfile,
    score: float,
    tier: str,
    objective: str,
    manual_review: bool = False,
) -> tuple:
    if manual_review:
        return "reserve", "manual_review", "Ultra"

    if score >= 70:
        priority = "P0"
    elif score >= 55:
        priority = "P1"
    elif score >= 40:
        priority = "P2"
    else:
        priority = "reserve"

    if profile.is_brand_collab:
        collab_type = "deepen_existing"
    elif objective == "review_authority" and tier in {"mid", "macro", "mega"}:
        collab_type = "paid_review"
    elif objective == "awareness" and tier in {"macro", "mega"}:
        collab_type = "sponsored_content"
    else:
        collab_type = "product_seeding" if tier in {"nano", "micro"} else "paid_review"

    cats = " ".join(profile.content_categories or []).lower()
    if any(kw in cats for kw in ["commute", "urban", "city"]):
        product = "Nyxel"
    elif any(kw in cats for kw in ["ebike", "e-bike", "electric"]):
        product = "Ultra E-Bike"
    elif any(kw in cats for kw in ["family", "kids", "child"]):
        product = "Nyxel Youth"
    else:
        product = "Ultra"

    return priority, collab_type, product


def _estimate_budget(
    profile: CreatorProfile,
    analysis: Dict[str, Any],
    tier: str,
    confidence: float,
    manual_review: bool = False,
) -> Tuple[int, str]:
    if manual_review:
        return 0, "Needs Review"

    base = COST_PROXY.get(profile.platform, COST_PROXY["youtube"]).get(tier, 500)
    avg_views = _avg_views(analysis) or 0
    content_multiplier = _content_type_multiplier(profile, analysis)
    if avg_views >= 100_000:
        multiplier = 1.35
    elif avg_views >= 30_000:
        multiplier = 1.15
    elif avg_views and avg_views < 5_000:
        multiplier = 0.75
    else:
        multiplier = 1.0
    multiplier *= content_multiplier
    conservative = int(base * multiplier * (0.80 + confidence * 0.20))
    low = max(50, int(conservative * 0.75))
    high = max(low, int(conservative * 1.25))
    return conservative, f"${low}-${high}"


def _generate_notes(
    profile: CreatorProfile,
    objective: str,
    priority: str,
    collab_type: str,
    data_quality_notes: str,
) -> str:
    collab_cn = {
        "deepen_existing": "深化现有合作",
        "product_seeding": "产品置换种草",
        "paid_review": "付费评测合作",
        "sponsored_content": "赞助内容合作",
        "manual_review": "人工复核后再定合作",
    }
    parts = [
        f"推荐目标：{OBJECTIVE_LABELS.get(objective, objective)}",
        f"建议合作：{collab_cn.get(collab_type, collab_type)}",
        f"触达优先级：{priority}",
    ]
    if profile.brand_relationship == "competitor_collab":
        parts.append("具备竞品受众截流潜力")
    if data_quality_notes:
        parts.append(f"数据提示：{data_quality_notes}")
    return "；".join(parts)


def _score_to_grade(score: float) -> str:
    if score >= 85:
        return "S"
    if score >= 70:
        return "A"
    if score >= 55:
        return "B"
    if score >= 40:
        return "C"
    return "D"

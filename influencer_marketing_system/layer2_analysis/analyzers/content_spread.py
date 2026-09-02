"""Content spread and engagement analyzer for Layer 2.

Evaluates creator content spread effectiveness:
- View count percentile ranking
- Engagement rate trends
- Cross-platform virality signals
- Average performance benchmarks
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile, ContentMetric


def analyze_content_spread(
    profile: CreatorProfile,
    recent_content: List[ContentMetric],
) -> Dict[str, Any]:
    """Analyze content spread and engagement effectiveness.

    Returns dict with: total_score (0-100), avg_views, avg_er, view_trend, virality signal.
    """
    if not recent_content:
        return _empty_result()

    views = [c.views for c in recent_content if c.views is not None]
    ers = []

    for c in recent_content:
        if c.views is not None and c.likes is not None and c.views > 0:
            er = round((c.likes / c.views) * 100, 2)
            ers.append(er)

    # 1. View count scoring (40%)
    if views:
        avg_views = sum(views) / len(views)
        max_views = max(views)
        total_views = sum(views)
        if profile.followers and profile.followers > 0:
            # Prefer reach efficiency when the public follower count is known.
            follower_ratio = avg_views / profile.followers
            view_score = min(follower_ratio * 100, 80)
            view_score_basis = "follower_ratio"
        else:
            # An unknown follower count must not silently become a 1,000-follower
            # creator. Use a conservative absolute-view benchmark instead.
            view_score = _absolute_view_score(avg_views)
            view_score_basis = "absolute_views_no_follower_count"
        # Bonus for high single videos
        if max_views > 100_000:
            view_score = min(view_score + 20, 100)
    else:
        avg_views = 0
        max_views = 0
        total_views = 0
        view_score = 0
        view_score_basis = "no_view_evidence"

    # 2. Engagement rate scoring (35%)
    if ers:
        avg_er = round(sum(ers) / len(ers), 2)
        # ER benchmarks: <0.5% poor, 0.5-2% avg, 2-5% good, >5% excellent
        if avg_er >= 5:
            er_score = 95
        elif avg_er >= 3:
            er_score = 80
        elif avg_er >= 2:
            er_score = 65
        elif avg_er >= 1:
            er_score = 45
        else:
            er_score = 25
    else:
        avg_er = 0.0
        er_score = 0

    # 3. View trend (15%). Never infer a trend from collection order or
    # unparseable dates: both are unrelated to when the content was published.
    dated_views = sorted(
        (published_at, c.views)
        for c in recent_content
        if c.views is not None and (published_at := _parse_published_at(c.published_at)) is not None
    )
    view_trend = _calc_view_trend([views for _, views in dated_views])
    trend_score = {"rising": 90, "stable": 70, "declining": 40}.get(view_trend)

    # 4. Cross-platform signal (10%)
    platform_score = 10  # Bonus for having content
    if profile.platform and "," in profile.platform:
        platform_score = 20  # Multi-platform creator

    # Missing metrics are unknown, not poor performance. Score only the
    # dimensions with observed evidence and normalize their configured weights.
    weighted_dimensions = [(platform_score, 0.10)]
    if views:
        weighted_dimensions.append((view_score, 0.40))
    if ers:
        weighted_dimensions.append((er_score, 0.35))
    if trend_score is not None:
        weighted_dimensions.append((trend_score, 0.15))
    available_weight = sum(weight for _, weight in weighted_dimensions)
    total = round(
        sum(score * weight for score, weight in weighted_dimensions) / available_weight,
        2,
    )

    if not views and not ers:
        performance_status = "unknown"
    elif view_trend == "unknown" or not ers:
        performance_status = "limited"
    else:
        performance_status = "evidence_backed"

    return {
        "total_score": min(total, 100),
        "grade": _score_to_grade(total),
        "dimensions": {
            "view_performance": round(view_score, 2),
            "engagement_rate": round(er_score, 2),
            "view_trend": round(trend_score, 2) if trend_score is not None else None,
            "cross_platform": round(platform_score, 2),
        },
        "avg_views": round(avg_views) if avg_views else None,
        "max_views": max_views if max_views else None,
        "total_views": total_views,
        "avg_engagement_rate": avg_er,
        "view_trend": view_trend,
        "content_count": len(views),
        "performance_status": performance_status,
        "scoring_confidence": _performance_confidence(views, ers, dated_views),
        "view_score_basis": view_score_basis,
        "notes": _generate_notes(avg_views, avg_er, view_trend, profile.followers or 0),
    }


def _absolute_view_score(avg_views: float) -> float:
    """Score observed reach conservatively when follower count is unknown."""
    if avg_views >= 100_000:
        return 90
    if avg_views >= 50_000:
        return 80
    if avg_views >= 20_000:
        return 70
    if avg_views >= 10_000:
        return 60
    if avg_views >= 5_000:
        return 50
    if avg_views >= 1_000:
        return 35
    return 20


def _calc_view_trend(views: List[int]) -> str:
    """Determine if views are rising, stable, or declining."""
    if len(views) < 3:
        return "unknown"
    first_half = sum(views[: len(views) // 2]) / max(len(views) // 2, 1)
    second_half = sum(views[len(views) // 2 :]) / max(len(views) - len(views) // 2, 1)
    ratio = second_half / max(first_half, 1)
    if ratio > 1.3:
        return "rising"
    if ratio < 0.7:
        return "declining"
    return "stable"


def _parse_published_at(value: Any) -> Optional[tuple]:
    """Return a sortable UTC-independent date tuple for supported ISO dates."""
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    date_part = text[:10].replace("/", "-")
    parts = date_part.split("-")
    if len(parts) != 3 or any(not part.isdigit() for part in parts):
        return None
    year, month, day = (int(part) for part in parts)
    days_in_month = (31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    if year < 1 or not 1 <= month <= 12 or not 1 <= day <= days_in_month[month - 1]:
        return None
    return year, month, day


def _performance_confidence(
    views: List[int], ers: List[float], dated_views: List[tuple],
) -> float:
    if not views and not ers:
        return 0.0
    available = 0
    if views:
        available += 1
    if ers:
        available += 1
    if len(dated_views) >= 3:
        available += 1
    return round(available / 3, 2)


def _generate_notes(avg_views: float, avg_er: float, trend: str, followers: int) -> str:
    parts = []
    follower_str = f"{followers/1000:.0f}K" if followers >= 1000 else str(followers)

    if avg_views and avg_views > followers:
        parts.append(f"播放量显著高于{follower_str}粉丝量级，传播力强")
    elif avg_views:
        parts.append(f"均播放{avg_views:.0f}，与{follower_str}粉丝量级匹配")

    if avg_er:
        if avg_er >= 5:
            parts.append(f"互动率{avg_er:.1f}%表现优异")
        elif avg_er >= 2:
            parts.append(f"互动率{avg_er:.1f}%处于健康区间")
        else:
            parts.append(f"互动率{avg_er:.1f}%，有提升空间")

    trend_cn = {"rising": "上升趋势", "stable": "稳定", "declining": "下降趋势", "unknown": "未知"}
    parts.append(f"播放趋势：{trend_cn.get(trend, '未知')}")

    return "；".join(parts)


def _score_to_grade(score: float) -> str:
    if score >= 85:
        return "A"
    if score >= 70:
        return "B"
    if score >= 55:
        return "C"
    return "D"


def _empty_result() -> Dict[str, Any]:
    return {
        "total_score": 0.0,
        "grade": "N/A",
        "dimensions": {"view_performance": None, "engagement_rate": None, "view_trend": None, "cross_platform": 0},
        "avg_views": None,
        "max_views": None,
        "total_views": 0,
        "avg_engagement_rate": 0.0,
        "view_trend": "unknown",
        "content_count": 0,
        "performance_status": "unknown",
        "scoring_confidence": 0.0,
        "view_score_basis": "no_view_evidence",
        "notes": "无内容证据，传播与互动表现未知",
    }

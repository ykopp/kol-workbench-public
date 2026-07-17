"""Industry trend analyzer for Layer 2.

Tracks industry-level trends:
- Topic/category heat over time
- Platform adoption shifts
- Content format evolution
- Emerging creator discovery signals
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from collections import Counter
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile


# Industry trend topics
TREND_TOPICS = {
    "smart_helmet": ["smart helmet", "led helmet", "bluetooth helmet", "intercom"],
    "ebike": ["ebike", "e-bike", "electric bike", "micromobility"],
    "urban_commute": ["urban cycling", "bike commute", "commuter", "city riding"],
    "safety_tech": ["mips", "nta", "safety rating", "crash test", "virginia tech"],
    "lifestyle": ["cycling lifestyle", "bike fashion", "cycling culture"],
    "family": ["kids helmet", "family cycling", "bike safety kids"],
}


def analyze_industry_trends(
    profiles: List[dict],
) -> Dict[str, Any]:
    """Analyze industry trends from creator profile data.

    Returns dict with: topic_distribution, platform_adoption, format_trends, insights.
    """
    if not profiles:
        return _empty_result()

    # 1. Topic distribution
    all_categories: List[str] = []
    for p in profiles:
        cats = p.get("content_categories", "")
        if isinstance(cats, str):
            cats = [c.strip() for c in cats.split("|") if c.strip()]
        all_categories.extend(cats)

    cat_counter = Counter(all_categories)
    topic_distribution = {}
    for topic, keywords in TREND_TOPICS.items():
        count = sum(
            category_count
            for cat, category_count in cat_counter.items()
            if any(kw in cat.lower() for kw in keywords)
        )
        topic_distribution[topic] = count

    # 2. Platform adoption
    platform_counter: Counter = Counter()
    for p in profiles:
        platform = p.get("platform", "unknown")
        platform_counter[platform] += 1

    total = platform_counter.total()
    platform_adoption = {
        k: round(v / max(total, 1) * 100, 1) for k, v in platform_counter.most_common()
    }

    # 3. Market distribution
    market_counter: Counter = Counter()
    for p in profiles:
        market = p.get("market", "") or "Unknown"
        market_counter[market] += 1

    market_distribution = dict(market_counter.most_common())

    # 4. Grade distribution
    grade_counter: Counter = Counter()
    for p in profiles:
        grade = p.get("grade", "") or "N/A"
        grade_counter[grade] += 1

    grade_distribution = dict(grade_counter.most_common())

    # 5. Insights
    insights = _generate_trend_insights(
        topic_distribution, platform_adoption, market_distribution, grade_distribution
    )

    return {
        "topic_distribution": topic_distribution,
        "platform_adoption": platform_adoption,
        "market_distribution": market_distribution,
        "grade_distribution": grade_distribution,
        "insights": insights,
        "total_profiles": len(profiles),
    }


def _generate_trend_insights(
    topics: Dict[str, int],
    platforms: Dict[str, float],
    markets: Dict[str, int],
    grades: Dict[str, int],
) -> List[str]:
    """Generate actionable insights from trend data."""
    insights = []

    # Topic insights
    if topics:
        top_topic = max(topics, key=lambda k: topics[k])
        if topics[top_topic] > 0:
            topic_names = {
                "smart_helmet": "智能头盔",
                "ebike": "E-bike",
                "urban_commute": "城市通勤",
                "safety_tech": "安全科技",
                "lifestyle": "骑行生活方式",
                "family": "家庭/儿童",
            }
            insights.append(
                f"最热门品类方向：{topic_names.get(top_topic, top_topic)} "
                f"({topics[top_topic]}个KOL关联)"
            )

    # Platform insights
    if platforms:
        yt_pct = platforms.get("youtube", 0)
        if yt_pct > 60:
            insights.append(f"YouTube主导({yt_pct}%)，TikTok/Instagram有扩展空间")

        multi_platform = sum(1 for v in platforms.values() if v > 10)
        if multi_platform >= 3:
            insights.append(f"多平台生态：{multi_platform}个平台覆盖超10%")

    # Quality insights
    if grades:
        a_b_count = grades.get("A", 0) + grades.get("B", 0)
        total_grades = sum(grades.values())
        if total_grades > 0:
            ab_pct = round(a_b_count / total_grades * 100, 1)
            if ab_pct < 20:
                insights.append(f"仅{ab_pct}% KOL达到A/B级，需加强优质KOL发掘")
            elif ab_pct > 40:
                insights.append(f"KOL质量良好：{ab_pct}%为A/B级")

    return insights[:8]


def _empty_result() -> Dict[str, Any]:
    return {
        "topic_distribution": {},
        "platform_adoption": {},
        "market_distribution": {},
        "grade_distribution": {},
        "insights": [],
        "total_profiles": 0,
    }

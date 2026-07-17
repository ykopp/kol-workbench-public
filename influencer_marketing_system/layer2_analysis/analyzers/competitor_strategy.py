"""Competitor strategy analyzer for Layer 2.

Analyzes competitor KOL strategy patterns:
- KOL action frequency comparison
- Platform mix differences
- Content strategy profiles
- Share of Voice estimation
- Key insights extraction
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional


# Known competitor strategy profiles from existing insights master document
COMPETITOR_PROFILES = {
    "Sena": {
        "strategy": "高频评测占位",
        "strength": "持续YouTube评测锁定比较决策阶段",
        "weakness": "PR总量不高，依赖KOL渠道",
        "platform_focus": "YouTube为主",
        "content_style": "Review/Tech",
    },
    "Bell": {
        "strategy": "结构化KOL运营",
        "strength": "品牌直提+评测/开箱+发布节奏三项领先",
        "weakness": "存在信任防守成本",
        "platform_focus": "YouTube + TikTok双引擎",
        "content_style": "Safety/Review",
    },
    "POC": {
        "strategy": "可验证结论叙事",
        "strength": "评测化叙事更容易被媒体和AI二次引用",
        "weakness": "",
        "platform_focus": "YouTube + PR",
        "content_style": "Technology/Safety",
    },
    "Giro": {
        "strategy": "评测化叙事+PR",
        "strength": "长期评测内容占据搜索",
        "weakness": "",
        "platform_focus": "YouTube + Trade Media",
        "content_style": "Safety/Review",
    },
    "LIVALL": {
        "strategy": "事件脉冲型传播",
        "strength": "节点爆发强(TikTok高播放)",
        "weakness": "平时连续叙事弱",
        "platform_focus": "TikTok爆发 + YouTube辅助",
        "content_style": "Technology/Commuting",
    },
    "UNIT 1": {
        "strategy": "内容即货架",
        "strength": "评测同时展示套装+配件+购买入口",
        "weakness": "",
        "platform_focus": "YouTube + Instagram",
        "content_style": "Technology/E-bike",
    },
    "ABUS": {
        "strategy": "安全工程定位",
        "strength": "欧洲市场安全认证优势",
        "weakness": "KOL动作量低",
        "platform_focus": "YouTube",
        "content_style": "Safety/General",
    },
    "Lazer": {
        "strategy": "稳定内容模板",
        "strength": "review/unboxing占比高，承接搜索流量",
        "weakness": "",
        "platform_focus": "YouTube",
        "content_style": "General/Review",
    },
}


def analyze_competitor_strategy(
    profiles: List[dict],
    competitor_brand_list: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Analyze competitor KOL strategies across brands.

    Args:
        profiles: List of profile dicts (from load_profiles + ranking data).
        competitor_brand_list: List of competitor brand names to analyze.

    Returns dict with: brand_comparison, top_competitors, insights, sov_estimation.
    """
    if not profiles:
        return _empty_result()

    if competitor_brand_list is None:
        competitor_brand_list = [
            "Sena", "Bell", "POC", "Giro", "LIVALL", "UNIT 1", "ABUS", "Lazer",
        ]

    # Group profiles by collab brand
    brand_profiles: Dict[str, List[dict]] = defaultdict(list)
    for p in profiles:
        for brand in competitor_brand_list:
            collab_list = p.get("collab_brand_list", "")
            if isinstance(collab_list, str):
                collab_list = [b.strip() for b in collab_list.split("|") if b.strip()]
            if brand.lower() in [b.lower() for b in collab_list]:
                brand_profiles[brand].append(p)
                break

    # Build comparison
    comparison = []
    for brand in competitor_brand_list:
        bps = brand_profiles.get(brand, [])
        profile_info = COMPETITOR_PROFILES.get(brand, {})

        avg_score = (
            sum(p.get("skill_score", 0) for p in bps) / len(bps) if bps else 0
        )
        platforms = Counter(p.get("platform", "unknown") for p in bps)

        comparison.append({
            "brand": brand,
            "kol_count": len(bps),
            "avg_skill_score": round(avg_score, 1),
            "top_platform": platforms.most_common(1)[0][0] if platforms else "—",
            "platform_mix": dict(platforms),
            "strategy": profile_info.get("strategy", "—"),
            "strength": profile_info.get("strength", "—"),
            "weakness": profile_info.get("weakness", "—"),
            "content_style": profile_info.get("content_style", "—"),
        })

    comparison.sort(key=lambda x: x["kol_count"], reverse=True)

    # Top competitors
    top_competitors = [
        c for c in comparison[:4] if c["kol_count"] > 0 or c["strategy"] != "—"
    ]

    # Generate insights
    insights = _generate_competitor_insights(comparison)

    # SoV estimation
    total = sum(c["kol_count"] for c in comparison)
    sov_estimation = {}
    for c in comparison:
        sov_estimation[c["brand"]] = round(
            (c["kol_count"] / total * 100) if total > 0 else 0, 1
        )

    return {
        "brand_comparison": comparison,
        "top_competitors": top_competitors,
        "insights": insights,
        "sov_estimation": sov_estimation,
        "brand_count": len(competitor_brand_list),
    }


def _generate_competitor_insights(comparison: List[dict]) -> List[str]:
    """Generate key insights from competitor comparison data."""
    insights = []

    # Most active competitor
    if comparison:
        most_active = max(comparison, key=lambda x: x["kol_count"])
        if most_active["kol_count"] > 0:
            insights.append(
                f"最活跃竞品：{most_active['brand']} "
                f"({most_active['kol_count']}个KOL关联，"
                f"策略：{most_active['strategy']})"
            )

    # Platform strategy patterns
    yt_focus = sum(1 for c in comparison if c["top_platform"] == "youtube")
    if yt_focus >= len(comparison) * 0.6:
        insights.append(
            f"{yt_focus}/{len(comparison)}个竞品以YouTube为主阵地，"
            f"TikTok/Instagram仍为辅助渠道"
        )

    # Score disparity
    scores = [c["avg_skill_score"] for c in comparison if c["avg_skill_score"] > 0]
    if scores:
        score_range = max(scores) - min(scores)
        if score_range > 20:
            top_brand = max(comparison, key=lambda x: x["avg_skill_score"])
            insights.append(
                f"品牌间KOL质量差异较大(Skill Score极差{score_range:.0f})，"
                f"最强品牌：{top_brand['brand']}(均分{top_brand['avg_skill_score']})"
            )

    # Lumos positioning
    lumos = next((c for c in comparison if c["brand"] == "Lumos"), None)
    if lumos:
        avg_others = sum(
            c["kol_count"] for c in comparison if c["brand"] != "Lumos"
        ) / max(len(comparison) - 1, 1)
        if lumos["kol_count"] < avg_others:
            insights.append(
                f"Lumos KOL动作({lumos['kol_count']})低于竞品均值({avg_others:.0f})，"
                f"需加强KOL拓展力度"
            )

    # Strategy gaps
    review_brands = [c["brand"] for c in comparison if "Review" in str(c.get("content_style", ""))]
    tech_brands = [c["brand"] for c in comparison if "Technology" in str(c.get("content_style", ""))]

    if review_brands:
        insights.append(f"评测型竞品：{', '.join(review_brands)}")
    if tech_brands:
        insights.append(f"科技型竞品：{', '.join(tech_brands)}")

    return insights[:8]


def _empty_result() -> Dict[str, Any]:
    return {
        "brand_comparison": [],
        "top_competitors": [],
        "insights": [],
        "sov_estimation": {},
        "brand_count": 0,
    }

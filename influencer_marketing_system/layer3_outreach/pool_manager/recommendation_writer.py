"""Recommendation reason generator.

Generates human-readable recommendation text based on:
- Scoring results
- Content characteristics
- Strategic fit assessment
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile


def generate_recommendation_reason(
    profile: CreatorProfile,
    score_data: Dict[str, Any],
    language: str = "zh",
) -> str:
    """Generate a structured recommendation reason.

    Args:
        profile: Creator profile.
        score_data: Scoring results from calculate_cooperation_score.
        language: 'zh' for Chinese, 'en' for English.

    Returns:
        Structured recommendation text.
    """
    dims = score_data.get("dimensions", {})
    total = score_data.get("total_score", 0)
    priority = score_data.get("priority", "")
    collab_type = score_data.get("suggested_collab_type", "")
    objective = score_data.get("recommended_objective_label") or score_data.get("recommended_objective", "")

    if language == "en":
        return _generate_en(profile, dims, total, priority, collab_type, objective, score_data)
    return _generate_zh(profile, dims, total, priority, collab_type, objective, score_data)


def _generate_zh(
    profile: CreatorProfile,
    dims: Dict[str, float],
    total: float,
    priority: str,
    collab_type: str,
    objective: str,
    score_data: Dict[str, Any],
) -> str:
    """Generate Chinese recommendation."""
    parts = []

    # Opening: overall assessment
    if total >= 70:
        parts.append(f"**{profile.name}** 综合合作潜力 {total:.0f} 分，强烈推荐优先触达。")
    elif total >= 55:
        parts.append(f"**{profile.name}** 合作潜力 {total:.0f} 分，建议列入第二梯队推进。")
    else:
        parts.append(f"**{profile.name}** 合作潜力 {total:.0f} 分，适合作为储备资源。")

    # Dimension highlights
    if dims:
        best_dim = max(dims, key=lambda k: dims[k])
        dim_names = {
            "recency": "近期活跃度",
            "frequency": "内容产出频率",
            "brand_fit": "品牌契合度",
            "estimated_roi": "预估投入产出比",
        }
        best_name = dim_names.get(best_dim, best_dim)
        parts.append(f"**核心优势**：{best_name} ({dims[best_dim]:.0f}/100)")

    if objective:
        parts.append(f"**推荐目标**：{objective}")

    # Platform & followers
    try:
        f = int(profile.followers) if profile.followers else 0
    except (TypeError, ValueError):
        f = 0
    follower_str = f"{f/1000:.0f}K" if f >= 1000 else str(f or "未知")
    parts.append(f"**平台**：{profile.platform} | **粉丝**：{follower_str}")

    # Categories
    if profile.content_categories:
        cats = "、".join(profile.content_categories[:4])
        parts.append(f"**内容方向**：{cats}")

    if score_data.get("suggested_product"):
        parts.append(f"**适合产品**：{score_data['suggested_product']}")

    # Collab strategy
    strategy_map = {
        "deepen_existing": "深化现有合作：升级品牌大使或新品首发评测",
        "product_seeding": "产品置换种草：提供样机换取真实体验内容",
        "paid_review": "付费评测合作：标准化评测流程+专属折扣码",
        "sponsored_content": "赞助内容合作：品牌植入+场景化内容",
        "manual_review": "人工复核：先确认账号地区、粉丝量、近期内容与联系方式",
    }
    strategy = strategy_map.get(collab_type, "根据预算和档期确认合作方式")
    parts.append(f"**合作策略**：{strategy}")

    evidence = score_data.get("evidence", [])
    if evidence:
        lines = []
        for item in evidence[:3]:
            title = item.get("title", "代表内容")
            url = item.get("url", "")
            metrics = _format_evidence_metrics(item, language="zh")
            lines.append(f"- {title} ({metrics}) {url}".strip())
        parts.append("**证据内容**：\n" + "\n".join(lines))

    # Priority & estimated cost
    priority_map = {"P0": "本周内", "P1": "两周内", "P2": "一个月内", "reserve": "季度内"}
    timeline = priority_map.get(priority, "适时")
    budget = score_data.get("budget_range_usd") or f"${score_data.get('estimated_budget_usd', 0)}"
    parts.append(f"**触达建议**：{timeline}通过{'YouTube DM' if profile.platform == 'youtube' else '平台私信'}联系 | **预估投入**：{budget}")

    if score_data.get("data_quality_notes"):
        parts.append(f"**数据提示**：{score_data['data_quality_notes']}")

    return "\n".join(parts)


def _generate_en(
    profile: CreatorProfile,
    dims: Dict[str, float],
    total: float,
    priority: str,
    collab_type: str,
    objective: str,
    score_data: Dict[str, Any],
) -> str:
    """Generate English recommendation."""
    parts = []

    if total >= 70:
        parts.append(f"**{profile.name}** scores {total:.0f} — high priority outreach recommended.")
    elif total >= 55:
        parts.append(f"**{profile.name}** scores {total:.0f} — second-tier candidate.")
    else:
        parts.append(f"**{profile.name}** scores {total:.0f} — reserve pool candidate.")

    if dims:
        best_dim = max(dims, key=lambda k: dims[k])
        dim_names = {"recency": "Recency", "frequency": "Frequency", "brand_fit": "Brand Fit", "estimated_roi": "Est. ROI"}
        parts.append(f"**Key strength**: {dim_names.get(best_dim, best_dim)} ({dims[best_dim]:.0f}/100)")

    if objective:
        parts.append(f"**Recommended objective**: {objective}")

    try:
        enf = int(profile.followers) if profile.followers else 0
    except (TypeError, ValueError):
        enf = 0
    follower_str = f"{enf/1000:.0f}K" if enf >= 1000 else str(enf or "N/A")
    parts.append(f"**Platform**: {profile.platform} | **Followers**: {follower_str}")

    if profile.content_categories:
        cats = ", ".join(profile.content_categories[:4])
        parts.append(f"**Content focus**: {cats}")

    if score_data.get("suggested_product"):
        parts.append(f"**Best-fit product**: {score_data['suggested_product']}")

    strategy_map = {
        "deepen_existing": "Deepen existing collaboration",
        "product_seeding": "Product seeding for authentic UGC",
        "paid_review": "Paid review with structured format",
        "sponsored_content": "Sponsored content integration",
        "manual_review": "Manual review before outreach",
    }
    parts.append(f"**Strategy**: {strategy_map.get(collab_type, 'Confirm based on budget')}")

    evidence = score_data.get("evidence", [])
    if evidence:
        lines = []
        for item in evidence[:3]:
            title = item.get("title", "Representative content")
            url = item.get("url", "")
            metrics = _format_evidence_metrics(item, language="en")
            lines.append(f"- {title} ({metrics}) {url}".strip())
        parts.append("**Evidence**:\n" + "\n".join(lines))

    budget = score_data.get("budget_range_usd") or f"${score_data.get('estimated_budget_usd', 0)}"
    contact = "YouTube DM" if profile.platform == "youtube" else "Platform DM"
    parts.append(f"**Contact**: {contact} | **Est. budget**: {budget}")

    return "\n".join(parts)


def _format_evidence_metrics(item: Dict[str, Any], language: str = "zh") -> str:
    metrics = []
    views = item.get("views")
    likes = item.get("likes")
    engagement = item.get("engagement_rate")
    published_at = item.get("published_at")
    if isinstance(views, int):
        metrics.append(f"{views:,} views")
    elif language == "zh":
        metrics.append("views未知")
    if isinstance(likes, int):
        metrics.append(f"{likes:,} likes")
    if isinstance(engagement, (int, float)):
        metrics.append(f"ER {engagement:.1f}%")
    if published_at:
        metrics.append(f"published {published_at}")
    return ", ".join(metrics) if metrics else ("数据待补" if language == "zh" else "data pending")

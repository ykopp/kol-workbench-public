"""Visualization components for Layer 2 dashboard.

Provides reusable Plotly chart functions for:
- KOL matrix bubble chart
- Competitor comparison radar chart
- Trend line charts
- Market distribution pie chart
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from typing import Any, Dict, List, Optional

import pandas as pd


def kol_bubble_chart(
    profiles: pd.DataFrame,
    score_key: str = "composite_score",
) -> "plotly.graph_objects.Figure":
    """KOL matrix bubble chart: X=fans, Y=score, size=score, color=platform."""
    import plotly.express as px

    df = profiles.copy()
    df["followers_int"] = pd.to_numeric(df.get("followers", 0), errors="coerce")
    df = df.dropna(subset=["followers_int"])

    if score_key not in df.columns:
        return px.scatter(title="No score data available")

    fig = px.scatter(
        df.head(100),
        x="followers_int",
        y=score_key,
        size=score_key,
        color=df.get("platform", "other"),
        hover_name=df.get("name", ""),
        labels={
            "followers_int": "粉丝量",
            score_key: "综合评分",
            "platform": "平台",
        },
        title="KOL 矩阵：粉丝量 vs 综合评分",
        height=500,
    )
    fig.update_layout(
        xaxis_title="粉丝量 (YouTube)",
        yaxis_title="综合评分",
        legend_title="平台",
    )
    return fig


def competitor_radar_chart(
    competition: List[Dict[str, Any]],
) -> "plotly.graph_objects.Figure":
    """Competitor comparison radar chart based on known strategy profiles."""
    import plotly.graph_objects as go

    if not competition:
        fig = go.Figure()
        fig.update_layout(title="竞品对比雷达图 (暂无数据)")
        return fig

    # Dimensions for radar
    dimensions = ["评测占位", "科技叙事", "安全叙事", "社媒活跃度", "PR能见度"]

    fig = go.Figure()
    for c in competition[:8]:
        brand = c["brand"]
        strategy = str(c.get("strategy", ""))
        content = str(c.get("content_style", ""))

        # Heuristic scoring based on strategy profile
        scores = [50, 50, 50, 50, 50]
        if "评测" in strategy or "Review" in content:
            scores[0] = 85
        if "Technology" in content or "tech" in content.lower():
            scores[1] = 80
        if "Safety" in content or "安全" in strategy:
            scores[2] = 80
        if c.get("kol_count", 0) > 3:
            scores[3] = 75
            scores[3] = min(100, 75 + c.get("kol_count", 0) * 5)
        if "PR" in content or "media" in str(c.get("strength", "")).lower():
            scores[4] = 70

        fig.add_trace(go.Scatterpolar(
            r=scores,
            theta=dimensions,
            name=brand,
            fill="toself",
            opacity=0.6,
        ))

    fig.update_layout(
        polar=dict(radialaxis=dict(visible=True, range=[0, 100])),
        title="竞品策略对比雷达图",
        height=500,
    )
    return fig


def trend_bar_chart(
    data: Dict[str, Any],
    x_key: str = "name",
    y_key: str = "composite_score",
    color_key: str = "",
    title: str = "Top KOL 综合评分",
) -> "plotly.graph_objects.Figure":
    """Bar chart for creator comparisons."""
    import plotly.express as px

    df_items = data.get(x_key, [])
    if isinstance(df_items, list):
        df = pd.DataFrame(df_items)
    else:
        df = pd.DataFrame([{"name": "—", y_key: 0}])

    if y_key not in df.columns or df.empty:
        return px.bar(title=title)

    fig = px.bar(
        df.head(15),
        x=x_key,
        y=y_key,
        color=color_key if color_key and color_key in df.columns else None,
        title=title,
        labels={x_key: "创作者", y_key: "评分"},
        height=400,
    )
    fig.update_layout(xaxis_tickangle=-45)
    return fig


def platform_pie_chart(
    platforms: Dict[str, float],
    title: str = "平台分布",
) -> "plotly.graph_objects.Figure":
    """Pie chart for platform adoption."""
    import plotly.express as px

    if not platforms:
        return px.pie(title=title)

    df = pd.DataFrame({
        "platform": list(platforms.keys()),
        "percentage": list(platforms.values()),
    })
    fig = px.pie(
        df,
        names="platform",
        values="percentage",
        title=title,
        height=350,
    )
    return fig

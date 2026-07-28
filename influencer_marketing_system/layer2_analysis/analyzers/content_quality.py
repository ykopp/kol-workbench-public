"""Content quality analyzer for Layer 2.

Evaluates creator content quality across dimensions:
- Structure completeness (review structure, production quality)
- Visual quality (video/image production standard)
- SEO coverage (keyword coverage, title optimization)
- Narrative ability (storytelling, viewer engagement signals)
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import re
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile, ContentMetric


# Quality keywords by dimension
STRUCTURE_KEYWORDS = {
    "review": ["review", "test", "试", "评测", "测评", "hands-on", "unboxing", "开箱"],
    "setup": ["setup", "install", "guide", "how to", "tutorial", "教程", "安装"],
    "comparison": ["vs", "versus", "compare", "对比", "比较", "reviewed"],
    "test_result": ["result", "verdict", "score", "should you buy", "结论", "结果"],
}

VISUAL_KEYWORDS = [
    "4k", "1080p", "slow motion", "drone", "cinematic", "high quality",
    "detailed", "close-up", "aerial",
]

SEO_PATTERNS = [
    (r"best\s+\w+\s+helmet", 3),
    (r"helmets?\s+for\s+\w+", 3),
    (r"\d{4}\s+(review|guide)", 2),
    (r"vs\s+\w+", 2),
    (r"(smart|led|mips|ebike|e-bike)\s+helmets?", 2),
]

NARRATIVE_KEYWORDS = [
    "story", "experience", "journey", "why i", "my honest", "real world",
    "daily", "commute", "everyday", "lifestyle",
]


def analyze_content_quality(
    profile: CreatorProfile,
    recent_content: List[ContentMetric],
) -> Dict[str, Any]:
    """Analyze content quality for a creator.

    Returns dict with: total_score (0-100), dimensions, notes, content_type_distribution.
    """
    if not recent_content:
        return _empty_result()

    titles = " ".join([c.title.lower() for c in recent_content if c.title])

    # 1. Structure completeness (30%)
    structure_score = _score_structure(titles, recent_content)

    # 2. Visual quality (20%)
    visual_score = _score_visual(titles, recent_content)

    # 3. SEO coverage (25%)
    seo_score = _score_seo(titles, profile)

    # 4. Narrative ability (25%)
    narrative_score = _score_narrative(titles, recent_content)

    total = round(
        structure_score * 0.30
        + visual_score * 0.20
        + seo_score * 0.25
        + narrative_score * 0.25,
        2,
    )

    # Content type distribution
    type_dist = {}
    for c in recent_content:
        ct = c.content_type or "Other"
        type_dist[ct] = type_dist.get(ct, 0) + 1

    return {
        "total_score": min(total, 100),
        "grade": _score_to_grade(total),
        "quality_status": "available",
        "dimensions": {
            "structure_completeness": structure_score,
            "visual_quality": visual_score,
            "seo_coverage": seo_score,
            "narrative_ability": narrative_score,
        },
        "notes": _generate_notes(total, structure_score, visual_score, seo_score, narrative_score),
        "content_type_distribution": type_dist,
        "content_count": len(recent_content),
    }


def _score_structure(titles: str, content: List[ContentMetric]) -> float:
    """Score how complete the content structure is."""
    score = 0.0
    found = set()

    for category, keywords in STRUCTURE_KEYWORDS.items():
        if any(kw in titles for kw in keywords):
            found.add(category)

    # Each structural element found adds points
    score = min(len(found) / len(STRUCTURE_KEYWORDS) * 80, 80)

    # Content type variety bonus
    content_types = {c.content_type for c in content if c.content_type}
    if len(content_types) >= 3:
        score += 20
    elif len(content_types) >= 2:
        score += 10

    return round(min(score, 100), 2)


def _score_visual(titles: str, content: List[ContentMetric]) -> float:
    """Score visual production quality based on keywords."""
    matches = sum(1 for kw in VISUAL_KEYWORDS if kw in titles)
    score = min(matches / max(len(VISUAL_KEYWORDS), 1) * 100, 100)

    # Boost for creators with video duration data (indicates more invested content)
    durations = [c.video_duration_sec for c in content if c.video_duration_sec]
    if durations:
        avg_dur = sum(durations) / len(durations)
        if avg_dur > 600:
            score = min(score + 20, 100)
        elif avg_dur > 300:
            score = min(score + 10, 100)

    return round(score, 2)


def _score_seo(titles: str, profile: CreatorProfile) -> float:
    """Score SEO optimization of content titles."""
    score = 0.0
    for pattern, weight in SEO_PATTERNS:
        if re.search(pattern, titles, re.IGNORECASE):
            score += weight * 10

    # Booster for having content categories (better topic coverage)
    if profile.content_categories:
        score += len(profile.content_categories) * 3

    return round(min(score, 100), 2)


def _score_narrative(titles: str, content: List[ContentMetric]) -> float:
    """Score storytelling and engagement ability."""
    matches = sum(1 for kw in NARRATIVE_KEYWORDS if kw in titles.lower())
    score = min(matches / max(len(NARRATIVE_KEYWORDS), 1) * 100, 80)

    # Engagement signal from like counts
    likes = [c.likes for c in content if c.likes]
    if likes:
        avg_likes = sum(likes) / len(likes)
        if avg_likes > 5000:
            score += 20
        elif avg_likes > 1000:
            score += 15
        elif avg_likes > 100:
            score += 10

    return round(min(score, 100), 2)


def _generate_notes(
    total: float, structure: float, visual: float, seo: float, narrative: float
) -> str:
    """Generate human-readable quality notes."""
    parts = []
    best = max(structure, visual, seo, narrative)
    worst = min(structure, visual, seo, narrative)

    if best == structure:
        parts.append("内容结构完整，具备评测要素")
    if best == visual:
        parts.append("视觉制作水平较高")
    if best == seo:
        parts.append("SEO关键词覆盖良好")
    if best == narrative:
        parts.append("叙事能力强，观众互动活跃")

    if worst == structure:
        parts.append("内容结构可进一步优化(review/setup/comparison)")
    if worst == visual:
        parts.append("视频/图像制作水平可提升")
    if worst == seo:
        parts.append("标题SEO关键词覆盖不足")
    if worst == narrative:
        parts.append("可增加叙事性内容提升观众粘性")

    return "；".join(parts) if parts else "内容质量一般"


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
        "quality_status": "unknown",
        "dimensions": {
            "structure_completeness": None,
            "visual_quality": None,
            "seo_coverage": None,
            "narrative_ability": None,
        },
        "notes": "无有效内容数据",
        "content_type_distribution": {},
        "content_count": 0,
    }

#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Weekly Report Generator
Generates a comprehensive markdown weekly sentiment report.
"""

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import setup_base_dir, make_run_id, today_str
from score_mentions import (
    load_all_raw_mentions, deduplicate,
    classify_topic, classify_sentiment, classify_severity, score_mention,
    apply_brand_relevance, filter_mentions_by_window, validate_mention,
)


def parse_published_at(value):
    """Parse collector timestamps; invalid or absent values are excluded from reports."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo:
        return parsed.astimezone().replace(tzinfo=None)
    return parsed


def load_recent_data(base_dir, days=7, now=None, include_quality=False):
    """Load, score, and retain only mentions published inside the report window."""
    now = now or datetime.now()
    all_mentions, quality_warnings = filter_mentions_by_window(
        load_all_raw_mentions(base_dir), days=days, now=now
    )
    deduped = deduplicate(all_mentions)
    recent_mentions = []
    for m in deduped:
        apply_brand_relevance(m)
        m["topic"] = classify_topic(m)
        m["sentiment"] = classify_sentiment(m)
        m["severity"] = classify_severity(m)
        m["data_quality"] = validate_mention(m)
        m["score"] = score_mention(m)
        recent_mentions.append(m)
    recent_mentions.sort(key=lambda x: x.get("score", 0), reverse=True)
    if include_quality:
        return recent_mentions, quality_warnings
    return recent_mentions


def get_high_quality_mentions(mentions, topic, min_score=5):
    return [
        m for m in mentions
        if m.get("topic") == topic
        and m.get("confidence") in ("high", "medium")
        and m.get("score", 0) >= min_score
    ]


def generate_report(base_dir, days=7, now=None, run_id=None):
    now = now or datetime.now()
    mentions, window_quality = load_recent_data(base_dir, days=days, now=now, include_quality=True)
    run_id = run_id or make_run_id()
    print(f"[Weekly Report] Run ID: {run_id}  Loaded {len(mentions)} mentions")

    today = now
    window_start = today - timedelta(days=days)
    period_str = f"{window_start.strftime('%Y-%m-%d')} 至 {today.strftime('%Y-%m-%d')}"

    # Stats
    total = len(mentions)
    by_source = Counter(m.get("source", "unknown") for m in mentions)
    by_sentiment = Counter(m.get("sentiment", "neutral") for m in mentions)
    by_topic = Counter(m.get("topic", "other") for m in mentions)
    by_severity = Counter(m.get("severity", "low") for m in mentions)
    by_product = Counter(m.get("product", "unknown") for m in mentions)
    by_platform = Counter(m.get("platform", "unknown") for m in mentions)

    by_quality = Counter(m.get("data_quality", "normal") for m in mentions)

    total_sentiment = sum(by_sentiment.values()) or 1
    pos_pct = round(by_sentiment.get("positive", 0) / total_sentiment * 100)
    neu_pct = round(by_sentiment.get("neutral", 0) / total_sentiment * 100)
    neg_pct = round(by_sentiment.get("negative", 0) / total_sentiment * 100)
    mixed_pct = round(by_sentiment.get("mixed", 0) / total_sentiment * 100)

    top_topics = by_topic.most_common(5)
    safety_mentions = get_high_quality_mentions(mentions, "safety")
    quality_mentions = get_high_quality_mentions(mentions, "quality")
    service_mentions = get_high_quality_mentions(mentions, "service")
    media_mentions = [m for m in mentions if m.get("topic") == "media"][:10]
    competitor_mentions = [m for m in mentions if m.get("brand_scope") == "competitor"]

    negative_mentions = [
        m for m in mentions
        if m.get("sentiment") in ("negative", "mixed")
        and m.get("score", 0) > 2
    ][:15]

    positive_mentions = [
        m for m in mentions
        if m.get("sentiment") == "positive"
        and m.get("score", 0) > 2
    ][:10]

    # Build report
    report = []
    report.append(f"# Lumos 舆情洞察周报\n")
    report.append(f"**周期**: {period_str}")
    report.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M UTC')}")
    report.append(f"**Run ID**: {run_id}\n")

    # Section 1: Summary
    report.append("## 1. 本周结论\n")
    total_neg = by_sentiment.get("negative", 0) + by_sentiment.get("mixed", 0)
    has_critical = by_severity.get("critical", 0) > 0
    has_high = by_severity.get("high", 0) > 0

    if has_critical:
        report.append("**态势**: 高风险 - 本周出现紧急级别告警，建议立即采取措施\n")
    elif has_high and total_neg > 5:
        report.append("**态势**: 关注 - 本周存在多个高价值负面提及\n")
    elif total > 20 and total_neg < 5:
        report.append("**态势**: 稳定 - 品牌声量健康，情绪整体正面\n")
    else:
        report.append(f"**态势**: 基线 - 声量较低，继续积累基线数据\n")

    if safety_mentions:
        risk_desc = safety_mentions[0].get("title", "")[:100]
        report.append(f"- **最大风险**: 安全相关提及 - \"{risk_desc}\"\n")
    elif quality_mentions:
        report.append("- **最大风险**: 产品/质量相关讨论\n")
    else:
        report.append("- **最大风险**: 本周无显著风险\n")

    if has_critical or has_high:
        report.append("- **建议行动**: 优先处理高风险告警，立即分配 owner 评估\n")
    elif total_neg > 3:
        report.append("- **建议行动**: 关注负面提及中的共性问题\n")
    else:
        report.append("- **建议行动**: 保持常规监控，关注竞品动态\n")
    report.append("")

    # Section 2: Volume & Channels
    report.append("## 2. 声量与渠道\n")
    report.append("| 数据源 | 提及量 | 占比 | 负面量 | 数据可信度 |")
    report.append("|--------|--------|------|--------|-----------|")
    for src, count in by_source.most_common():
        pct = round(count / total * 100) if total > 0 else 0
        neg_count = sum(
            1 for m in mentions
            if m.get("source") == src and m.get("sentiment") in ("negative", "mixed")
        )
        confidence = "高" if src in ("reddit", "youtube") else "中"
        report.append(f"| {src} | {count} | {pct}% | {neg_count} | {confidence} |")
    report.append(
        f"\n**总提及量**: {total} | 正面 {pos_pct}% / 中性 {neu_pct}% / 负面 {neg_pct}% / 混合 {mixed_pct}%"
    )
    anomaly_count = by_quality.get("anomaly", 0)
    if anomaly_count > 0:
        report.append(f" | 数据异常 {anomaly_count} 条")
    report.append("\n")

    excluded_for_time = window_quality["missing_published_at"] + window_quality["invalid_published_at"]
    if excluded_for_time:
        report.append(
            f"**时间字段质量警告**: 已排除 {excluded_for_time} 条缺失或无效 published_at 的记录"
            f"（缺失 {window_quality['missing_published_at']}，无效 {window_quality['invalid_published_at']}）。\n"
        )

    # Section 3: Risks & Negatives
    report.append("## 3. 风险与负面\n")
    if negative_mentions:
        report.append("| 等级 | 主题 | 来源 | 摘要 | 链接 |")
        report.append("|------|------|------|------|------|")
        for m in negative_mentions[:10]:
            severity_icon = {"high": "高危", "medium": "关注", "low": "低", "critical": "紧急"}.get(m.get("severity", ""), "")
            report.append(
                f"| {severity_icon} | {m.get('topic', '-')} "
                f"| {m.get('platform', '-')} "
                f"| {m.get('content_excerpt', '')[:100]} "
                f"| [{m.get('title', '链接')[:30]}]({m.get('source_url', '#')}) |"
            )
    else:
        report.append("本周无明显负面提及。\n")
    report.append("")

    # Section 4: Safety
    if safety_mentions:
        report.append("## 4. 安全相关提及\n")
        report.append("| 来源 | 摘要 | 链接 |")
        report.append("|------|------|------|")
        for m in safety_mentions[:5]:
            report.append(
                f"| {m.get('platform', '-')} "
                f"| {m.get('content_excerpt', '')[:150]} "
                f"| [{m.get('title', '链接')[:30]}]({m.get('source_url', '#')}) |"
            )
        report.append("")

    # Section 5: User concerns
    purchase_qs = [m for m in mentions if m.get("topic") == "purchase_question"]
    report.append("## 5. 用户疑虑\n")
    if purchase_qs:
        report.append("| 疑虑 | 渠道 | 用户原话 |")
        report.append("|------|------|----------|")
        for m in purchase_qs[:5]:
            report.append(
                f"| {m.get('title', '-')[:60]} "
                f"| {m.get('platform', '-')} "
                f"| {m.get('content_excerpt', '')[:100]} |"
            )
    else:
        report.append("本周无明显购买疑虑讨论。\n")
    report.append("")

    # Section 6: Product & Service
    report.append("## 6. 产品与售后问题\n")
    quality_neg = quality_mentions[:5]
    service_neg = service_mentions[:5]
    if quality_neg or service_neg:
        entries = quality_neg + service_neg
        report.append("| 问题 | 涉及产品 | 渠道 | 建议 Owner |")
        report.append("|------|----------|------|------------|")
        for m in entries[:5]:
            report.append(
                f"| {m.get('content_excerpt', '')[:80]} "
                f"| {m.get('product', 'unknown')} "
                f"| {m.get('platform', '-')} "
                f"| {m.get('action_owner', '待分配')} |"
            )
    else:
        report.append("本周无明显产品/售后问题。\n")
    report.append("")

    # Section 7: Competitor Voices (from competitors.json)
    report.append("## 7. 竞品声音\n")
    if competitor_mentions:
        # Group by competitor brand
        competitor_brand_mentions = defaultdict(list)
        for m in competitor_mentions:
            text = (m.get("title", "") + " " + m.get("content_excerpt", "")).lower()
            for brand in ["sena", "thousand", "abus", "woom"]:
                if brand in text:
                    competitor_brand_mentions[brand].append(m)
                    break
            else:
                competitor_brand_mentions["other"].append(m)
        for brand, items in sorted(competitor_brand_mentions.items()):
            brand_label = brand.capitalize() if brand != "other" else "其他"
            report.append(f"### {brand_label} ({len(items)} 条)\n")
            for m in items[:3]:
                report.append(
                    f"- [{m.get('title', '-')[:80]}]({m.get('source_url', '#')}) "
                    f"— {m.get('content_excerpt', '')[:120]}\n"
                )
    else:
        report.append("本周无明显竞品提及。\n")
    report.append("")

    # Section 8: Media
    if media_mentions:
        report.append("## 8. 媒体报道与评测\n")
        report.append("| 媒体 | 标题 | 情绪 | 链接 |")
        report.append("|------|------|------|------|")
        for m in media_mentions[:8]:
            sentiment_icon = {"positive": "正面", "neutral": "中性", "negative": "负面", "mixed": "混合"}.get(m.get("sentiment", ""), "")
            report.append(
                f"| {m.get('platform', '-')} "
                f"| {m.get('title', '-')[:60]} "
                f"| {sentiment_icon} "
                f"| [{m.get('title', '链接')[:20]}]({m.get('source_url', '#')}) |"
            )
        report.append("")

    # Section 9: Data Sources & Limitations
    report.append("## 9. 数据来源与局限\n")
    report.append("| 数据源 | 采集方式 | 成功量 | 局限 |")
    report.append("|--------|----------|--------|------|")
    limitations = {
        "reddit": "仅覆盖预设子版块；有速率限制",
        "youtube": "需要 API key；每日 quota 限制",
        "web": "基于搜索摘要，非全文",
    }
    for src, count in sorted(by_source.items()):
        report.append(f"| {src} | API / Search | {count} 条 | {limitations.get(src, '搜索摘要')} |")
    report.append("")
    report.append("- 未覆盖通道：Amazon Reviews (待导入)、客服数据 (待导入)、Instagram/Facebook (二期)")

    report_text = "\n".join(report)

    # Save with run_id to avoid overwrites
    weekly_dir = base_dir / "reports" / "weekly"
    weekly_dir.mkdir(parents=True, exist_ok=True)
    today_str_val = today_str()
    out_path = weekly_dir / f"{run_id}_weekly_sentiment_report.md"
    latest_path = weekly_dir / f"{today_str_val}_weekly_sentiment_report.md"

    with open(out_path, "w") as f:
        f.write(report_text)
    try:
        if latest_path.exists() or latest_path.is_symlink():
            latest_path.unlink()
        latest_path.symlink_to(out_path.name)
    except Exception:
        with open(latest_path, "w") as f:
            f.write(report_text)

    print(f"[Weekly Report] Generated: {out_path}")

    return {
        "path": str(out_path),
        "total": total,
        "positive_pct": pos_pct,
        "neutral_pct": neu_pct,
        "negative_pct": neg_pct,
        "mixed_pct": mixed_pct,
        "quality_warnings": window_quality,
    }


if __name__ == "__main__":
    base_dir = setup_base_dir()
    result = generate_report(base_dir)
    print(f"[Weekly Report] Done. {result['total']} mentions processed.")

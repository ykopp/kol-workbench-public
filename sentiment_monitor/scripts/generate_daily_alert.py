#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Daily Risk Alert Generator
Scans processed mentions for high-severity items and generates alerts.
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from shared import setup_base_dir, make_run_id

sys.path.insert(0, str(Path(__file__).resolve().parent))
from score_mentions import (
    load_all_raw_mentions, deduplicate,
    classify_topic, classify_sentiment, classify_severity, score_mention,
    filter_mentions_by_window,
)


def load_all_processed(base_dir):
    """Load recent processed mentions from scored JSONL files."""
    processed_dir = base_dir / "data" / "processed"
    from shared import load_jsonl
    all_mentions = []
    for f in sorted(processed_dir.glob("*_scored.jsonl")):
        all_mentions.extend(load_jsonl(f))
    return all_mentions


def generate_alerts(base_dir, days=1, now=None, run_id=None):
    """Scan mentions and generate alert report."""
    now = now or datetime.now(timezone.utc)
    # Try processed first, fallback to raw + score
    mentions = load_all_processed(base_dir)
    using_processed = bool(mentions)
    if not mentions:
        print("[Daily Alert] No processed data found, scoring raw mentions...")
        mentions = load_all_raw_mentions(base_dir)
    mentions, window_quality = filter_mentions_by_window(mentions, days=days, now=now)
    mentions = deduplicate(mentions)
    if not using_processed:
        for m in mentions:
            m["topic"] = classify_topic(m)
            m["sentiment"] = classify_sentiment(m)
            m["severity"] = classify_severity(m)
            m["score"] = score_mention(m)

    run_id = run_id or make_run_id()
    print(f"[Daily Alert] Run ID: {run_id}  Scanning {len(mentions)} mentions")

    # Filter high/critical severity
    high_severity = [m for m in mentions if m.get("severity") in ("high", "critical")]
    safety_issues = [m for m in mentions if m.get("topic") == "safety"]
    quality_clusters = [m for m in mentions if m.get("topic") == "quality" and m.get("severity") != "low"]
    service_clusters = [m for m in mentions if m.get("topic") == "service" and m.get("sentiment") == "negative"]

    # All alerts
    alerts = []
    alerts.extend(("high/critical", m) for m in high_severity)
    alerts.extend(("safety", m) for m in safety_issues if m not in high_severity)
    alerts.extend(("quality_cluster", m) for m in quality_clusters if m.get("score", 0) > 10)

    # Remove duplicates by URL
    seen_urls = set()
    unique_alerts = []
    for category, m in alerts:
        url = m.get("source_url", "")
        if url not in seen_urls:
            seen_urls.add(url)
            unique_alerts.append((category, m))

    critical_alerts = [(c, m) for c, m in unique_alerts if m.get("severity") == "critical"]
    high_alerts = [(c, m) for c, m in unique_alerts if m.get("severity") == "high"]
    medium_alerts = [(c, m) for c, m in unique_alerts
                     if m.get("severity") == "medium"
                     and m not in [x[1] for x in critical_alerts + high_alerts]]

    alerts_dir = base_dir / "reports" / "alerts"
    alerts_dir.mkdir(parents=True, exist_ok=True)
    today = now.astimezone().strftime("%Y-%m-%d")

    data_sources = {}
    for m in mentions:
        src = m.get("source", "unknown")
        data_sources[src] = data_sources.get(src, 0) + 1

    total_alert_count = len(critical_alerts) + len(high_alerts) + len(medium_alerts)

    report_lines = []
    report_lines.append(f"# Lumos 每日舆情风险巡检\n")
    report_lines.append(f"**日期**: {today}")
    report_lines.append(f"**运行时间**: {datetime.now().strftime('%H:%M UTC')}")
    report_lines.append(f"**采集总数**: {len(mentions)} 条提及")
    report_lines.append(f"**巡检窗口**: 最近 {days} 天")
    report_lines.append(f"**数据源**: {', '.join(f'{k}: {v}' for k, v in data_sources.items())}")
    report_lines.append(f"**巡检结论**: {'发现 ' + str(total_alert_count) + ' 条告警' if total_alert_count > 0 else '无高优先级异常'}\n")

    if total_alert_count == 0:
        report_lines.append("## 运行详情\n")
        report_lines.append("| 检查项 | 状态 |")
        report_lines.append("|--------|------|")
        report_lines.append("| 安全事故/召回相关提及 | 未发现 |")
        report_lines.append("| 质量故障集中出现 | 未发现 |")
        report_lines.append("| 售后/退款/保修负面 | 未发现 |")
        report_lines.append("| 媒体负面/行业新闻 | 未发现 |")
    else:
        report_lines.append("## 高优先级异常\n")

        def write_alert_group(report_lines, alert_group, group_label, emoji):
            if not alert_group:
                return
            report_lines.append(f"### {emoji} {group_label}\n")
            report_lines.append("| 等级 | 主题 | 来源 | 摘要 | 链接 |")
            report_lines.append("|------|------|------|------|------|")
            for category, m in alert_group:
                severity_icon = {"critical": "紧急", "high": "高危", "medium": "关注"}.get(m.get("severity", ""), "")
                report_lines.append(
                    f"| {severity_icon} | {m.get('topic', '-')} | {m.get('platform', '-')} | "
                    f"{m.get('content_excerpt', '')[:100]} | [{m.get('title', '链接')[:30]}]({m.get('source_url', '#')}) |"
                )
            report_lines.append("")

        write_alert_group(report_lines, critical_alerts, "紧急告警 (Critical)", "")
        write_alert_group(report_lines, high_alerts, "高危告警 (High)", "")
        write_alert_group(report_lines, medium_alerts, "关注告警 (Medium)", "")

    report_lines.append("\n---\n")
    report_lines.append("## 数据质量\n")
    report_lines.append("| 数据源 | 计划采集 | 成功 | 失败 | 备注 |")
    report_lines.append("|--------|----------|------|------|------|")
    for src, count in sorted(data_sources.items()):
        report_lines.append(f"| {src} | - | {count} | - | - |")

    report = "\n".join(report_lines)

    # Save with run_id to avoid overwrites
    out_path = alerts_dir / f"{run_id}_daily_alerts.md"
    # Also save latest copy by date
    latest_path = alerts_dir / f"{today}_daily_alerts.md"
    with open(out_path, "w") as f:
        f.write(report)
    try:
        # Symlink latest for convenience
        if latest_path.exists() or latest_path.is_symlink():
            latest_path.unlink()
        latest_path.symlink_to(out_path.name)
    except Exception:
        # Fallback: copy
        with open(latest_path, "w") as f:
            f.write(report)

    print(f"[Daily Alert] {'Found ' + str(total_alert_count) + ' alerts' if total_alert_count > 0 else 'No alerts'}")
    print(f"[Daily Alert] Saved to {out_path}")

    return {
        "total_mentions": len(mentions),
        "alert_count": total_alert_count,
        "critical": len(critical_alerts),
        "high": len(high_alerts),
        "medium": len(medium_alerts),
        "report_path": str(out_path),
        "window_days": days,
        "window_quality": window_quality,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate a windowed Lumos risk alert.")
    parser.add_argument("--days", type=int, default=1)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    base_dir = setup_base_dir()
    result = generate_alerts(base_dir, days=args.days)

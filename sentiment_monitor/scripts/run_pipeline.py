#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Main Pipeline Orchestrator (v6)
Runs all collection, scoring, persistence, and report generation steps.

Usage:
    python3 run_pipeline.py weekly      # Weekly sentiment insight
    python3 run_pipeline.py biweekly    # Bi-weekly competitor review
    python3 run_pipeline.py full        # Comprehensive manual trigger

Architecture:
    Collect (Reddit + YouTube + Web) -> Score (unified classification) -> Persist (SQLite) -> Report
"""

import argparse
import json
import os
import signal
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shared import setup_base_dir, load_env, make_run_id, today_str

# Load env at module level
load_env()

from score_mentions import score_and_save, deduplicate
try:
    from persistence import init_db, upsert_mentions, record_run, save_trend_snapshot
    SQLITE_AVAILABLE = True
except ImportError:
    SQLITE_AVAILABLE = False
    print("[WARN] SQLite module not available - skipping persistence")

# Phase 4 availability
CRAWL4AI_AVAILABLE = False
try:
    from crawl4ai_enhancer import enhance_urls_sync
    CRAWL4AI_AVAILABLE = True
except ImportError:
    pass

SCRAPLING_AVAILABLE = False
try:
    from scrapling_fetcher import SCRAPLING_AVAILABLE as _SA
    SCRAPLING_AVAILABLE = _SA
except ImportError:
    pass

COMPETITOR_AVAILABLE = False
try:
    from competitor_monitor import run_full_competitor_check
    COMPETITOR_AVAILABLE = True
except ImportError:
    pass


def log(msg, phase="PIPELINE"):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [{phase}] {msg}")


def safe_import_collect(module_name):
    """Import collector module with graceful fallback."""
    try:
        return __import__(module_name), True
    except Exception as e:
        log(f"Failed to import {module_name}: {e}", "COLLECT")
        return None, False


def run_collection_step(base_dir, step_name, module_name, fallback_arg=None, **collect_kwargs):
    """Run a collection step with error handling."""
    log(f"Step: {step_name}", "COLLECT")
    try:
        mod, ok = safe_import_collect(module_name)
        if not ok:
            return [], {
                "attempts": [{"method": module_name}], "status": "failed",
                "fresh_count": 0, "last_success_at": None,
                "error": f"could not import {module_name}",
            }
        args = (base_dir,) if fallback_arg is None else (base_dir, fallback_arg)
        result = mod.collect(*args, **collect_kwargs)
        status = getattr(mod, "get_last_collection_status", lambda: {})()
        return (result if result else []), status
    except Exception as e:
        log(f"  {step_name} failed: {e}", "COLLECT")
        return [], {
            "attempts": [{"method": module_name}], "status": "failed",
            "fresh_count": 0, "last_success_at": None, "error": str(e),
        }


def _normalize_source_status(status, fallback_method):
    status = dict(status or {})
    status.setdefault("attempts", [{"method": fallback_method}])
    status.setdefault("status", "empty")
    status.setdefault("fresh_count", 0)
    status.setdefault("last_success_at", None)
    status.setdefault("error", None)
    return status


def collect_sources(base_dir, run_id, days, web_source, search_results_file):
    """Collect only fresh input for this run and return auditable source outcomes."""
    _, reddit_status = run_collection_step(
        base_dir, "Reddit", "collect_reddit", days=days, run_id=run_id
    )
    _, youtube_status = run_collection_step(
        base_dir, "YouTube", "collect_youtube", days=days, run_id=run_id
    )
    log("Step: Web mentions", "COLLECT")
    _, web_status = run_collection_step(
        base_dir,
        "Web mentions",
        "collect_web_mentions",
        mode=web_source,
        search_results_file=search_results_file,
        days=days,
        run_id=run_id,
    )
    return {
        "reddit": _normalize_source_status(reddit_status, "collect_reddit"),
        "youtube": _normalize_source_status(youtube_status, "collect_youtube"),
        "web": _normalize_source_status(web_status, "collect_web_mentions"),
    }


def _pipeline_status(sources, stages):
    core_failures = {
        name for name in ("scoring", "persistence", "report")
        if stages.get(name, {}).get("status") == "failed"
    }
    if core_failures & {"scoring", "report"}:
        return "failed", 1
    if "persistence" in core_failures:
        return "partial", 1
    degraded_sources = any(
        status.get("status") not in ("success", "empty") for status in sources.values()
    )
    degraded_stages = any(
        status.get("status") in ("failed", "partial") for status in stages.values()
    )
    if sources and all(
        status.get("status") in ("failed", "skipped", "unavailable")
        for status in sources.values()
    ):
        return "failed", 2
    return ("partial", 2) if degraded_sources or degraded_stages else ("success", 0)


def write_run_summary(base_dir, run_id, mode, days, sources, now=None, stages=None):
    ended_at = now or datetime.now(timezone.utc)
    ended_at = ended_at.replace(tzinfo=timezone.utc) if ended_at.tzinfo is None else ended_at.astimezone(timezone.utc)
    warnings = []
    stages = dict(stages or {})
    for name, status in sources.items():
        source_status = status.get("status", "unknown")
        if source_status not in ("success", "empty"):
            warnings.append(f"{name}: {source_status} ({status.get('error') or 'no fresh mentions'})")
        elif source_status == "success" and not status.get("fresh_count"):
            warnings.append(f"{name}: success reported with zero fresh mentions")
    for name, stage in stages.items():
        if stage.get("status") in ("failed", "partial"):
            warnings.append(f"{name}: {stage.get('status')} ({stage.get('error') or 'stage degraded'})")
    pipeline_status, exit_code = _pipeline_status(sources, stages)
    summary = {
        "run_id": run_id,
        "mode": mode,
        "status": pipeline_status,
        "exit_code": exit_code,
        "window_days": days,
        "window_start": (ended_at - timedelta(days=days)).isoformat(),
        "window_end": ended_at.isoformat(),
        "generated_at": ended_at.isoformat(),
        "sources": sources,
        "stages": stages,
        "quality_warnings": warnings,
    }
    path = base_dir / "data" / "processed" / "latest_run_summary.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
    log(f"Run summary saved to {path}", "SUMMARY")
    return summary


def run_persist(base_dir, scored_result, mode):
    """Persist scored mentions to SQLite for trend analysis."""
    if not SQLITE_AVAILABLE:
        return {"status": "failed", "error": "SQLite module is unavailable"}
    try:
        init_db(base_dir)
        upsert_mentions(scored_result.get("mentions", []), scored_result.get("run_id", ""), base_dir)
        record_run(scored_result.get("run_id", ""), mode, scored_result, base_dir)
        save_trend_snapshot(scored_result.get("mentions", []), base_dir)
        return {"status": "success", "error": None}
    except Exception as e:
        log(f"Persistence failed (non-blocking): {e}", "DB")
        return {"status": "failed", "error": str(e)}


def run_scrapling_social(base_dir, enabled=False, timeout_sec=20):
    """Run optional social-page probes in an isolated, killable process."""
    if not enabled:
        return [], {"status": "skipped", "error": "disabled by default"}
    if not SCRAPLING_AVAILABLE:
        return [], {"status": "unavailable", "error": "Scrapling is not installed"}

    marker = "__SCRAPLING_SOCIAL_JSON__"
    worker = f"""
import json
from scrapling_fetcher import ScraplingFetcher
targets = {{
    "instagram": ["https://www.instagram.com/explore/tags/lumoshelmet/"],
    "tiktok": ["https://www.tiktok.com/search?q=lumos%20helmet"],
}}
rows = []
fetcher = ScraplingFetcher(output_dir={json.dumps(str(Path(base_dir) / 'data' / 'scrapling_output'))})
for platform, urls in targets.items():
    for url in urls:
        result = fetcher.fetch(url)
        rows.append({{"platform": platform, "url": url, "success": bool(result.get("success")), "error": result.get("error")}})
print({json.dumps(marker)} + json.dumps(rows))
"""
    process = subprocess.Popen(
        [sys.executable, "-c", worker],
        cwd=Path(__file__).resolve().parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=max(3.0, float(timeout_sec)))
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            process.kill()
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                process.kill()
            process.communicate()
        return [], {
            "status": "partial",
            "error": f"Scrapling social probes exceeded {float(timeout_sec):.0f}s budget",
        }

    payload = None
    for line in reversed(f"{stdout}\n{stderr}".splitlines()):
        if marker not in line:
            continue
        try:
            payload = json.loads(line.split(marker, 1)[1])
        except json.JSONDecodeError:
            payload = None
        break
    if not isinstance(payload, list):
        return [], {
            "status": "failed",
            "error": (stderr or stdout or "Scrapling returned no structured result")[-300:],
        }
    success_count = sum(bool(row.get("success")) for row in payload if isinstance(row, dict))
    return payload, {
        "status": "success" if success_count == len(payload) and payload else "partial",
        "success_count": success_count,
        "attempted_count": len(payload),
        "error": None if success_count == len(payload) and payload else "one or more social probes failed",
    }


def run_weekly(base_dir, days=7, web_source="auto", search_results_file=None, run_id=None, write_summary_file=True, now=None, social_scraping=False):
    log("=" * 60, "WEEKLY")
    log("Starting weekly sentiment insight pipeline (v6)", "WEEKLY")
    log(f"Phase: SQLite={'on' if SQLITE_AVAILABLE else 'off'} "
        f"Crawl4AI={'on' if CRAWL4AI_AVAILABLE else 'off'}", "WEEKLY")
    log("=" * 60, "WEEKLY")

    run_id = run_id or make_run_id()
    window_now = now or datetime.now(timezone.utc)
    sources = collect_sources(base_dir, run_id, days, web_source, search_results_file)

    # Step 4: Scrapling is opt-in because these probes are slow, anti-bot prone,
    # and currently diagnostic only; they do not enter the scored mention set.
    log("Step: optional Scrapling social probes", "COLLECT")
    scrapling_results, scrapling_stage = run_scrapling_social(
        base_dir,
        enabled=social_scraping,
        timeout_sec=float(os.environ.get("SCRAPLING_SOCIAL_BUDGET_SECONDS", "20")),
    )
    if scrapling_stage["status"] != "success":
        log(f"  Scrapling {scrapling_stage['status']}: {scrapling_stage.get('error')}", "SCRP")

    # Step 5: Score
    log("Step: Scoring all mentions", "SCORE")
    stages = {"social_scraping": scrapling_stage}
    scored = {"total": 0, "mentions": [], "run_id": run_id}
    try:
        scored = score_and_save(base_dir, days=days, now=window_now, run_id=run_id)
        stages["scoring"] = {"status": "success", "error": None}
        log(f"  Scored: {scored['total']} mentions (after dedup)", "SCORE")
    except Exception as e:
        stages["scoring"] = {"status": "failed", "error": str(e)}
        log(f"  Scoring failed: {e}", "SCORE")

    # Step 5.5: Persist to SQLite
    log("Step: Persisting to SQLite", "DB")
    if stages["scoring"]["status"] == "success":
        stages["persistence"] = run_persist(base_dir, scored, "weekly")
    else:
        stages["persistence"] = {"status": "skipped", "error": "scoring failed"}

    # Step 6: Weekly report
    log("Step: Generating weekly report", "REPORT")
    result = {"total": 0}
    try:
        from generate_weekly_report import generate_report
        result = generate_report(base_dir, days=days, now=window_now, run_id=run_id)
        stages["report"] = {"status": "success", "error": None}
        log(f"  Report: {result['total']} mentions, "
            f"P:{result['positive_pct']}% N:{result['neutral_pct']}% Neg:{result['negative_pct']}%", "REPORT")
    except Exception as e:
        stages["report"] = {"status": "failed", "error": str(e)}
        log(f"  Report generation failed: {e}", "REPORT")

    # Phase 4: Crawl4AI enhancement
    if CRAWL4AI_AVAILABLE:
        log("Post-processing: Crawl4AI deep enhancement", "C4AI")
        processed_dir = base_dir / "data" / "processed"
        all_urls = []
        for f in sorted(processed_dir.glob(f"{run_id}_mentions_scored.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        m = json.loads(line.strip() or "{}")
                        if m.get("source_url") and m.get("severity") in ("high", "critical"):
                            all_urls.append(m.get("source_url"))
                    except json.JSONDecodeError:
                        continue
        unique_urls = list(dict.fromkeys(all_urls))[:10]
        if unique_urls:
            try:
                results = enhance_urls_sync(unique_urls, str(base_dir / "data" / "enhanced"))
                log(f"  Crawl4AI: {sum(1 for r in results if r.get('success'))}/{len(results)} successful", "C4AI")
            except Exception as e:
                log(f"  Crawl4AI failed: {e}", "C4AI")

    log("=" * 60, "WEEKLY")
    log(f"Weekly pipeline complete: {scored.get('total', 0)} mentions", "WEEKLY")
    log("=" * 60, "WEEKLY")
    if write_summary_file:
        summary = write_run_summary(base_dir, run_id, "weekly", days, sources, now=window_now, stages=stages)
        result.update({
            "run_id": run_id,
            "pipeline_status": summary["status"],
            "exit_code": summary["exit_code"],
            "stages": stages,
        })
    return result


def load_competitors(base_dir):
    """Load competitor configuration from competitors.json."""
    config_path = base_dir / "data" / "competitors.json"
    if not config_path.exists():
        log(f"Competitors config not found: {config_path}", "BIWEEKLY")
        return {}
    with open(config_path) as f:
        return json.load(f)


def get_competitor_brands(competitor_config):
    """Extract brand names grouped by tier from competitor config."""
    tiers = {}
    for key, comp in competitor_config.get("competitors", {}).items():
        tier = comp.get("tier", "other")
        if tier not in tiers:
            tiers[tier] = []
        tiers[tier].append(comp.get("brand_name", key))
    return tiers


def run_biweekly(base_dir, days=14, web_source="auto", search_results_file=None, run_id=None, collect_data=True, write_summary_file=True, now=None):
    log("=" * 60, "BIWEEKLY")
    log("Starting bi-weekly competitor review pipeline (v6)", "BIWEEKLY")
    log("=" * 60, "BIWEEKLY")

    run_id = run_id or make_run_id()
    window_now = now or datetime.now(timezone.utc)
    sources = collect_sources(base_dir, run_id, days, web_source, search_results_file) if collect_data else {}
    stages = {}

    # Website monitoring (new)
    website_results = []
    try:
        from collect_competitor_website import collect as collect_website
        log("Step: Competitor Website Monitor", "WEBSITE")
        website_results = collect_website(base_dir)
        stages["website_monitor"] = {"status": "success", "error": None}
        log(f"  Website monitoring: {len(website_results)} competitors scanned", "WEBSITE")
    except Exception as e:
        stages["website_monitor"] = {"status": "partial", "error": str(e)}
        log(f"  Website monitoring failed (non-blocking): {e}", "WEBSITE")

    # Score
    scored = {"total": 0, "mentions": [], "run_id": run_id}
    try:
        scored = score_and_save(base_dir, days=days, now=window_now, run_id=run_id)
        stages["scoring"] = {"status": "success", "error": None}
        log(f"  Scored: {scored['total']} mentions", "BIWEEKLY")
    except Exception as e:
        stages["scoring"] = {"status": "failed", "error": str(e)}
        log(f"  Scoring failed: {e}", "BIWEEKLY")

    # Persist
    if stages["scoring"]["status"] == "success":
        stages["persistence"] = run_persist(base_dir, scored, "biweekly")
    else:
        stages["persistence"] = {"status": "skipped", "error": "scoring failed"}

    # Crawl4AI
    if CRAWL4AI_AVAILABLE:
        log("Crawl4AI competitor deep extraction", "C4AI")
        processed_dir = base_dir / "data" / "processed"
        urls = []
        for f in sorted(processed_dir.glob("*_mentions_scored.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        m = json.loads(line.strip() or "{}")
                        if m.get("source_url") and m.get("severity") in ("high", "critical"):
                            urls.append(m.get("source_url"))
                    except json.JSONDecodeError:
                        continue
        unique_urls = list(dict.fromkeys(urls))[:15]
        if unique_urls:
            try:
                enhance_urls_sync(unique_urls, str(base_dir / "data" / "enhanced"))
            except Exception as e:
                log(f"  Crawl4AI failed: {e}", "C4AI")

    # Generate biweekly report
    today = today_str()
    report = []
    report.append(f"# Lumos 竞品双周复盘\n")
    report.append(f"**周期**: {today}")
    report.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    report.append(f"**Run ID**: {scored.get('run_id', 'N/A')}\n")

    report.append("## 1. 本期核心变化\n")
    competitor_mentions = [m for m in scored.get("mentions", [])
                         if m.get("brand_scope") == "competitor"]
    if competitor_mentions:
        report.append(f"本期捕获竞品相关提及 {len(competitor_mentions)} 条。\n")
    else:
        report.append("本期未捕获显著竞品动态。\n")

    # Load competitor config
    competitor_config = load_competitors(base_dir)
    competitor_brands = get_competitor_brands(competitor_config)

    # Tier display labels
    tier_labels = {
        "direct": "直接竞品",
        "design": "城市/设计型",
        "premium": "传统高端",
        "kids": "儿童头盔",
    }

    # Generate competitor sections dynamically from config
    for tier_id, brands in competitor_brands.items():
        tier_label = tier_labels.get(tier_id, tier_id)
        report.append(f"## {tier_label}\n")
        report.append("| 品牌 | 提及量 | 正面 | 负面 | 来源 | 关键动态 |")
        report.append("|------|--------|------|------|------|----------|")
        for brand in brands:
            brand_lower = brand.lower()
            # Multi-signal brand matching: keyword in text + brand_scope + query
            brand_mentions = [
                m for m in scored.get("mentions", [])
                if (
                    brand_lower in (m.get("title", "") + " " + m.get("content_excerpt", "") + " " + m.get("query", "")).lower()
                    or (m.get("brand_scope") == "competitor" and brand_lower in m.get("query", "").lower())
                )
            ]
            pos = sum(1 for m in brand_mentions if m.get("sentiment") == "positive")
            neg = sum(1 for m in brand_mentions if m.get("sentiment") == "negative")
            top_title = brand_mentions[0].get("title", "-")[:80] if brand_mentions else "-"
            mention_sources = set(m.get("source", "?") for m in brand_mentions)
            source_str = "+".join(sorted(mention_sources)) if mention_sources else "-"
            report.append(f"| {brand} | {len(brand_mentions)} | {pos} | {neg} | {source_str} | {top_title} |")
        report.append("")

    report.append("## Amazon 评价与价格\n")
    report.append("（待接入：Amazon Reviews CSV、竞品价格/BSR 数据 — 目前手动维护）\n")

    # Website monitoring results
    if website_results:
        report.append("## 独立站监控\n")
        for wr in website_results:
            brand = wr.get("brand_name", wr.get("competitor", "unknown"))
            report.append(f"### {brand}\n")
            report.append(f"- 主页: {wr.get('homepage', '-')}\n")

            prices = wr.get("prices", [])
            if prices:
                report.append(f"- 价格: {', '.join(f'${p}' for p in prices[:5])}\n")
            else:
                report.append("- 价格: 未捕获到明确价格信息\n")

            discounts = wr.get("discounts", [])
            if discounts:
                report.append(f"- 促销关键词: {', '.join(discounts[:5])}\n")

            news_count = wr.get("news_count", 0)
            report.append(f"- 新闻/博客: {news_count} 条\n")
            summaries = wr.get("news_summaries", [])
            for s in summaries[:3]:
                report.append(f"  - {s[:100]}\n")

            trends = wr.get("google_trends")
            if trends:
                report.append(f"- Google 搜索趋势 (3m): 均值 {trends.get('avg_3m')}, 趋势 {trends.get('trend')}\n")

            social = wr.get("social_activity", {})
            if social and not social.get("_note"):
                for platform, data in social.items():
                    status = "可访问" if data.get("success") else "不可访问"
                    report.append(f"- {platform}: {status} ({data.get('url', '-')})\n")

            report.append("")
    else:
        report.append("## 独立站监控\n")
        report.append("（本次未进行独立站监控采集，或所有站点不可达）\n")
        report.append("")

    report.append("## 媒体/KOL 动态\n")
    media_mentions = [m for m in scored.get("mentions", []) if m.get("topic") == "media"]
    if media_mentions:
        report.append("| 媒体 | 品牌 | 情绪 | 标题 | 链接 |")
        report.append("|------|------|------|------|------|")
        for m in media_mentions[:10]:
            sent_icon = {"positive": "正面", "neutral": "中性", "negative": "负面"}.get(m.get("sentiment", ""), "")
            url = m.get("source_url", "#")
            report.append(
                f"| {m.get('platform', '-')} | {m.get('brand_scope', 'unknown')} "
                f"| {sent_icon} | {m.get('title', '-')[:60]} | [查看]({url}) |"
            )
    else:
        report.append("本期无明显媒体/KOL 提及。\n")
    report.append("")

    report.append("## 用户抱怨点\n")
    qs_mentions = [m for m in scored.get("mentions", [])
                   if m.get("topic") in ("quality", "service")
                   and m.get("sentiment") in ("negative", "mixed")]
    if qs_mentions:
        report.append("| 品牌 | 问题类型 | 涉及产品 | 摘要 | 链接 |")
        report.append("|------|----------|----------|------|------|")
        for m in qs_mentions[:10]:
            url = m.get("source_url", "#")
            report.append(
                f"| {m.get('brand_scope', 'unknown')} | {m.get('topic', '-')} "
                f"| {m.get('product', '-')} | {m.get('content_excerpt', '')[:100]} | [查看]({url}) |"
            )
    else:
        report.append("本期无显著用户抱怨提及。\n")
    report.append("")

    report.append("## 数据洞察\n")

    # Top mentions by score with links
    top_mentions = [m for m in scored.get("mentions", [])
                    if m.get("source_url") and m.get("score", 0) > 5][:8]
    if top_mentions:
        report.append("### 高价值提及\n")
        for m in top_mentions:
            url = m.get("source_url", "#")
            title = m.get("title", "")[:80] or "链接"
            topic_cn = {"safety": "安全", "quality": "质量", "service": "售后",
                        "media": "评测", "competitor": "竞品", "price": "价格",
                        "purchase_question": "购买疑虑"}.get(m.get("topic", ""), m.get("topic", ""))
            report.append(f"- [{topic_cn}] [{title}]({url})\n")
        report.append("")

    # Media/KOL findings with links
    media_with_links = [m for m in media_mentions if m.get("source_url")][:5]
    if media_with_links:
        report.append("### 媒体/评测链接\n")
        for m in media_with_links:
            report.append(f"- [{m.get('title', '链接')[:80]}]({m.get('source_url', '#')})\n")
        report.append("")

    # Crawl4AI enhanced URLs
    enhanced_dir = base_dir / "data" / "enhanced"
    if enhanced_dir.exists():
        enhanced_files = sorted(enhanced_dir.glob("*.json"))
        if enhanced_files:
            report.append("### Crawl4AI 深度抓取内容\n")
            for ef in enhanced_files[:5]:
                try:
                    with open(ef) as f:
                        edata = json.load(f)
                    eu = edata.get("url", "")
                    et = edata.get("title", "")[:80] or "内容"
                    if eu:
                        report.append(f"- [{et}]({eu})\n")
                except Exception:
                    pass
            report.append("")

    report.append(f"\n*报告由 Lumos 竞品监控系统自动生成 | Run ID: {scored.get('run_id', 'N/A')}*\n")

    biweekly_dir = base_dir / "reports" / "biweekly"
    biweekly_dir.mkdir(parents=True, exist_ok=True)
    out_path = biweekly_dir / f"{scored.get('run_id', make_run_id())}_competitor_review.md"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(report))
    stages["report"] = {"status": "success", "error": None}
    log(f"Bi-weekly report saved to {out_path}", "BIWEEKLY")

    log("=" * 60, "BIWEEKLY")
    log("Bi-weekly pipeline complete", "BIWEEKLY")
    log("=" * 60, "BIWEEKLY")
    if write_summary_file:
        summary = write_run_summary(
            base_dir, run_id, "biweekly", days, sources, now=window_now, stages=stages
        )
        pipeline_status, exit_code = summary["status"], summary["exit_code"]
    else:
        pipeline_status, exit_code = _pipeline_status(sources, stages)
    return {
        "path": str(out_path),
        "total": scored.get("total", 0),
        "run_id": run_id,
        "pipeline_status": pipeline_status,
        "exit_code": exit_code,
        "stages": stages,
    }


def run_full(base_dir, days=30, web_source="auto", search_results_file=None, run_id=None, now=None, social_scraping=False):
    log("=" * 80, "FULL")
    log("STARTING COMPREHENSIVE ANALYSIS (manual trigger v6)", "FULL")
    log(f"SQLite={'on' if SQLITE_AVAILABLE else 'off'} "
        f"Crawl4AI={'on' if CRAWL4AI_AVAILABLE else 'off'} "
        f"Scrapling={'on' if SCRAPLING_AVAILABLE else 'off'}", "FULL")
    log("=" * 80, "FULL")

    run_id = run_id or make_run_id()
    window_now = now or datetime.now(timezone.utc)
    sources = collect_sources(base_dir, run_id, days, web_source, search_results_file)
    stages = {}

    scrapling_results, scrapling_stage = run_scrapling_social(
        base_dir,
        enabled=social_scraping,
        timeout_sec=float(os.environ.get("SCRAPLING_SOCIAL_BUDGET_SECONDS", "20")),
    )
    stages["social_scraping"] = scrapling_stage

    # Scoring
    scored = {"total": 0, "mentions": [], "run_id": run_id}
    try:
        scored = score_and_save(base_dir, days=days, now=window_now, run_id=run_id)
        stages["scoring"] = {"status": "success", "error": None}
        log(f"  Scored: {scored['total']} mentions", "FULL")
        log(f"  By source: {scored.get('by_source', {})}", "FULL")
        log(f"  By sentiment: {scored.get('by_sentiment', {})}", "FULL")
        log(f"  By topic: {scored.get('by_topic', {})}", "FULL")
        log(f"  By severity: {scored.get('by_severity', {})}", "FULL")
    except Exception as e:
        stages["scoring"] = {"status": "failed", "error": str(e)}
        log(f"  Scoring failed: {e}", "FULL")

    # Persist
    if stages["scoring"]["status"] == "success":
        stages["persistence"] = run_persist(base_dir, scored, "full")
    else:
        stages["persistence"] = {"status": "skipped", "error": "scoring failed"}

    # Weekly report
    weekly_result = {"total": 0}
    try:
        from generate_weekly_report import generate_report
        weekly_result = generate_report(base_dir, days=days, now=window_now, run_id=run_id)
        stages["report"] = {"status": "success", "error": None}
        log(f"  Weekly report: {weekly_result['total']} mentions", "FULL")
    except Exception as e:
        stages["report"] = {"status": "failed", "error": str(e)}
        log(f"  Weekly report failed: {e}", "FULL")

    # Bi-weekly report
    biweekly_result = run_biweekly(
        base_dir, days=days, web_source=web_source, search_results_file=search_results_file,
        run_id=run_id, collect_data=False, write_summary_file=False, now=window_now
    )
    stages["biweekly_report"] = {
        "status": "success" if biweekly_result.get("stages", {}).get("report", {}).get("status") == "success" else "partial",
        "error": biweekly_result.get("stages", {}).get("report", {}).get("error"),
    }
    if biweekly_result.get("exit_code"):
        stages["report"] = {
            "status": "failed",
            "error": "biweekly sub-pipeline failed during full run",
        }

    # Competitor intelligence
    competitor_result = run_competitor(base_dir, run_id=run_id)
    stages["competitor_report"] = competitor_result["stage"]
    if competitor_result.get("exit_code"):
        stages["report"] = {
            "status": "failed",
            "error": competitor_result["stage"].get("error") or "competitor report failed",
        }

    # Crawl4AI
    enhanced = []
    if CRAWL4AI_AVAILABLE:
        log("Crawl4AI deep enhancement", "C4AI")
        processed_dir = base_dir / "data" / "processed"
        urls = []
        for f in sorted(processed_dir.glob("*_mentions_scored.jsonl")):
            with open(f) as fh:
                for line in fh:
                    try:
                        m = json.loads(line.strip() or "{}")
                        if m.get("source_url") and m.get("severity") in ("high", "critical"):
                            urls.append(m.get("source_url"))
                    except json.JSONDecodeError:
                        continue
        unique_urls = list(dict.fromkeys(urls))[:20]
        if unique_urls:
            try:
                enhanced = enhance_urls_sync(unique_urls, str(base_dir / "data" / "enhanced"))
                log(f"  Crawl4AI enhanced: {sum(1 for e in enhanced if e.get('success'))} URLs", "C4AI")
            except Exception as e:
                log(f"  Crawl4AI failed: {e}", "C4AI")

    log("=" * 80, "FULL")
    log("COMPREHENSIVE ANALYSIS COMPLETE", "FULL")
    log(f"  Mentions: {scored.get('total', 0)} | Crawl4AI: {len(enhanced)} | Scrapling: {len(scrapling_results)}", "FULL")
    log("=" * 80, "FULL")
    summary = write_run_summary(base_dir, run_id, "full", days, sources, now=window_now, stages=stages)
    return {
        **weekly_result,
        "run_id": run_id,
        "pipeline_status": summary["status"],
        "exit_code": summary["exit_code"],
        "stages": stages,
    }


def run_competitor(base_dir, run_id=None):
    """Run competitor intelligence: Amazon prices + FB ads + page snapshots + Google ads."""
    log("=" * 60, "COMPETITOR")
    log("Starting competitor intelligence check", "COMPETITOR")
    log("=" * 60, "COMPETITOR")

    if not COMPETITOR_AVAILABLE:
        log("competitor_monitor.py not available - skipping", "COMPETITOR")
        return {
            "pipeline_status": "failed",
            "exit_code": 1,
            "run_id": run_id or make_run_id(),
            "stage": {"status": "failed", "error": "competitor_monitor.py is unavailable"},
        }

    try:
        from competitor_monitor import run_full_competitor_check
        run_full_competitor_check(base_dir)
        log("Competitor intelligence complete", "COMPETITOR")
        return {
            "pipeline_status": "success",
            "exit_code": 0,
            "run_id": run_id or make_run_id(),
            "stage": {"status": "success", "error": None},
        }
    except Exception as e:
        log(f"Competitor check failed: {e}", "COMPETITOR")
        return {
            "pipeline_status": "failed",
            "exit_code": 1,
            "run_id": run_id or make_run_id(),
            "stage": {"status": "failed", "error": str(e)},
        }


def main():
    parser = argparse.ArgumentParser(description="Run the Lumos sentiment-monitor pipeline.")
    parser.add_argument("phase", nargs="?", default="weekly", choices=("weekly", "biweekly", "full", "competitor"))
    parser.add_argument("--days", type=int, help="Fresh collection window in days.")
    parser.add_argument("--base-dir", help="Sentiment monitor root directory; defaults to auto-detection.")
    parser.add_argument("--web-source", choices=("auto", "last30days", "file", "none"), default="auto")
    parser.add_argument("--search-results-file", help="JSON or JSONL search results for --web-source=file.")
    parser.add_argument(
        "--social-scraping",
        action="store_true",
        help="Opt in to bounded Instagram/TikTok Scrapling probes (diagnostic only).",
    )
    args = parser.parse_args()
    if args.days is not None and args.days < 1:
        parser.error("--days must be at least 1")

    if args.base_dir:
        base_dir = Path(args.base_dir).expanduser()
        if not base_dir.is_dir():
            parser.error(f"--base-dir is not a directory: {base_dir}")
        base_dir = base_dir.resolve()
    else:
        base_dir = setup_base_dir()
    phase = args.phase

    log(f"Lumos Sentiment Monitor v6 - Phase: {phase}", "MAIN")
    log(f"Base dir: {base_dir}", "MAIN")

    phases = {"weekly": run_weekly, "biweekly": run_biweekly, "full": run_full, "competitor": run_competitor}

    if phase not in phases:
        log(f"Unknown phase: {phase}. Use: weekly / biweekly / full / competitor", "MAIN")
        sys.exit(1)

    default_days = {"weekly": 7, "biweekly": 14, "full": 30}.get(phase, 1)
    pipeline_run_id = make_run_id()
    try:
        if phase == "competitor":
            result = phases[phase](base_dir, run_id=pipeline_run_id)
        else:
            phase_kwargs = {
                "days": args.days or default_days,
                "web_source": args.web_source,
                "search_results_file": args.search_results_file,
                "run_id": pipeline_run_id,
            }
            if args.social_scraping and phase in {"weekly", "full"}:
                phase_kwargs["social_scraping"] = True
            result = phases[phase](base_dir, **phase_kwargs)
    except Exception as exc:
        log(f"Pipeline failed: {exc}", "MAIN")
        write_run_summary(
            base_dir,
            pipeline_run_id,
            phase,
            args.days or default_days,
            {},
            stages={"report": {"status": "failed", "error": str(exc)}},
        )
        return 1
    if phase == "competitor":
        write_run_summary(
            base_dir,
            pipeline_run_id,
            phase,
            default_days,
            {},
            stages={"report": result.get("stage", {"status": "failed", "error": "missing result"})},
        )
    log(f"Pipeline completed: {phase}", "MAIN")
    if isinstance(result, dict):
        return int(result.get("exit_code", 0) or 0)
    return 0


if __name__ == "__main__":
    sys.exit(main())

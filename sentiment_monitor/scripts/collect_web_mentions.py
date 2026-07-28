#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Web Mentions Collector
Defines search queries. In scheduled runs, the pipeline orchestrator
executes actual searches via the WebSearch agent.
"""

import argparse
import json
from pathlib import Path
import sys

from shared import setup_base_dir, make_run_id, now_iso

# The manual Streamlit action invokes this script from sentiment_monitor/.
# Add the workspace root so the shared KOL evidence adapter is importable there.
_WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(_WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(_WORKSPACE_ROOT))

_LAST_COLLECTION_STATUS = {}


# ── Search Queries (ALL English, ALL overseas) ──────────────
SEARCH_CONFIG = {
    "lumos_general": {
        "query": '"Lumos helmet" OR "Lumos Ultra" OR "Lumos Nyxel" OR "Lumos Kickstart" OR "Lumos Firefly"',
        "priority": "P0", "brand_scope": "lumos",
    },
    "trade_media": {
        "query": 'site:bicycleretailer.com OR site:bikebiz.com OR site:cyclingindustry.news OR site:bike-eu.com "Lumos" OR "smart helmet"',
        "priority": "P0", "brand_scope": "lumos",
    },
    "review_media": {
        "query": 'site:bikeradar.com OR site:cyclingweekly.com OR site:road.cc OR site:electricbikereport.com OR site:gearjunkie.com OR site:outdoorgearlab.com OR site:dcrainmaker.com "Lumos"',
        "priority": "P0", "brand_scope": "lumos",
    },
    "lumos_negative": {
        "query": '"Lumos helmet" problem OR complaint OR issue OR broken OR defect OR recall OR warranty OR refund',
        "priority": "P0", "brand_scope": "lumos",
    },
    "lumos_safety": {
        "query": '"Lumos" crash OR accident OR injury OR "saved my life" OR "helmet failed" OR safety',
        "priority": "P0", "brand_scope": "lumos",
    },
    "lumos_reviews": {
        "query": '"Lumos" "smart helmet" review OR "hands-on" OR unboxing OR "first look" OR "tested"',
        "priority": "P1", "brand_scope": "lumos",
    },
    "tech_media": {
        "query": 'site:theverge.com OR site:engadget.com OR site:gizmodo.com OR site:wired.com OR site:techcrunch.com "Lumos helmet" OR "smart bike helmet"',
        "priority": "P1", "brand_scope": "lumos",
    },
    "competitor_general": {
        "query": '"Sena smart helmet" OR "Thousand helmet" review OR "Abus cycling helmet" review OR "woom helmet" OR "woom READY" review OR comparison',
        "priority": "P1", "brand_scope": "competitor",
    },
    "competitor_reddit": {
        "query": 'site:reddit.com "Sena helmet" OR "Thousand helmet" OR "Abus helmet" OR "woom helmet" OR "smart bike helmet" review',
        "priority": "P1", "brand_scope": "competitor",
    },
    "category_comparison": {
        "query": '"best smart bike helmet" OR "smart helmet comparison" OR "bike helmet with lights" OR "best cycling helmet 2026"',
        "priority": "P1", "brand_scope": "category",
    },
    "hacker_news": {
        "query": 'site:news.ycombinator.com "Lumos helmet" OR "smart helmet" OR "bike helmet"',
        "priority": "P1", "brand_scope": "lumos",
    },
    "producthunt": {
        "query": 'site:producthunt.com "Lumos helmet" OR "smart helmet" OR "bike light"',
        "priority": "P1", "brand_scope": "lumos",
    },
    "ebike_media": {
        "query": 'site:electrek.co OR site:nbda.com OR site:thelatzreport.com.au OR site:ebike-mtb.com "Lumos" OR "smart helmet" OR "e-bike helmet"',
        "priority": "P1", "brand_scope": "lumos",
    },
    "category_trends": {
        "query": '"bike helmet with turn signals" OR "bike helmet brake light" OR "LED bike helmet" OR "connected cycling helmet"',
        "priority": "P2", "brand_scope": "category",
    },
    # === Kids Helmet (Snapix) ===
    "kids_lumos": {
        "query": '"Lumos Nyxel Kids" OR "Lumos kids helmet" OR "Snapix helmet" review',
        "priority": "P0", "brand_scope": "lumos",
    },
    "kids_category": {
        "query": '"best kids bike helmet" OR "toddler bike helmet" OR "kids helmet with lights" OR "children bike helmet safety"',
        "priority": "P1", "brand_scope": "category",
    },
    "kids_competitor": {
        "query": '"Nutcase kids helmet" OR "Giro kids helmet" OR "Bell kids helmet" OR "Thousand Jr helmet" review',
        "priority": "P2", "brand_scope": "competitor",
    },
}


def get_last_collection_status():
    return dict(_LAST_COLLECTION_STATUS)


def _status(status, fresh_count=0, error=None, attempts=None):
    global _LAST_COLLECTION_STATUS
    _LAST_COLLECTION_STATUS = {
        "attempts": attempts or [],
        "status": status,
        "fresh_count": fresh_count,
        "last_success_at": now_iso() if fresh_count else None,
        "error": error,
    }


def _read_search_results(path):
    """Read JSON/JSONL results from an operator or an adapter output directory."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    files = sorted(path.rglob("*.json")) + sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    results = []
    errors = []
    for file_path in files:
        try:
            if file_path.suffix == ".jsonl":
                with open(file_path, encoding="utf-8") as handle:
                    payload = [json.loads(line) for line in handle if line.strip()]
            else:
                with open(file_path, encoding="utf-8") as handle:
                    payload = json.load(handle)
        except (OSError, ValueError) as exc:
            errors.append(f"{file_path.name}: {str(exc)[:200]}")
            continue
        if isinstance(payload, dict):
            payload = payload.get("results") or payload.get("items") or payload.get("mentions") or []
        if isinstance(payload, list):
            results.extend(item for item in payload if isinstance(item, dict) and item.get("url"))
    return results, errors


def _get_last30days_runner():
    """Import the JSON-producing adapter only when a run requests it."""
    from influencer_marketing_system.scripts.import_last30days_evidence import run_last30days
    return run_last30days


def _brand_scope(base_dir, text):
    evidence = text.lower()
    if any(term in evidence for term in ("lumos", "ridelumos", "snapix")):
        return "lumos"
    try:
        with open(base_dir / "data" / "competitors.json", encoding="utf-8") as handle:
            competitors = json.load(handle).get("competitors", {})
        terms = [key for key in competitors]
        terms.extend(str(config.get("brand_name", "")) for config in competitors.values())
        if any(term and term.lower() in evidence for term in terms):
            return "competitor"
    except (OSError, ValueError, TypeError):
        pass
    return "category"


def _last30days_results(base_dir, output_path):
    """Map last30days JSON evidence to the web collector's normalized inputs."""
    with open(output_path, encoding="utf-8") as handle:
        payload = json.load(handle)
    items_by_source = payload.get("items_by_source", {})
    if not isinstance(items_by_source, dict):
        raise ValueError("last30days JSON is missing items_by_source")

    results = []
    for source, items in items_by_source.items():
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            metadata = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
            engagement = item.get("engagement") if isinstance(item.get("engagement"), dict) else {}
            title = str(item.get("title") or item.get("snippet") or "")
            snippet = str(item.get("snippet") or item.get("content") or item.get("text") or "")
            query = str(metadata.get("query") or item.get("query") or payload.get("topic") or "")
            results.append({
                "url": item["url"],
                "title": title,
                "snippet": snippet,
                "date": item.get("published_at") or item.get("date") or "",
                "query": query,
                "platform": item.get("platform") or source,
                "brand_scope": _brand_scope(base_dir, f"{title} {snippet} {query}"),
                "score": engagement.get("views") or engagement.get("upvotes") or engagement.get("score") or 0,
                "num_comments": engagement.get("comments") or engagement.get("num_comments") or 0,
                "source_provenance": {
                    "collector": "last30days",
                    "source": source,
                    "item_id": item.get("item_id") or item.get("source_item_id"),
                    "output_path": str(output_path),
                },
            })
    return results


def _run_last30days(base_dir, run_id, days):
    """Run the shared JSON adapter; compact Markdown output is never consumed."""
    topic = f"Lumos, smart bike helmet, competitor and customer mentions from the last {days} days"
    try:
        output_path = _get_last30days_runner()(topic, base_dir / "data")
        return _last30days_results(base_dir, output_path), None
    except (ImportError, OSError, RuntimeError, ValueError, json.JSONDecodeError) as exc:
        return [], str(exc)[:500]


def collect(base_dir, mode="none", search_results_file=None, days=7, run_id=None):
    """
    Save a search plan and import only results obtained from the selected source.
    Planning alone is always recorded as skipped rather than a successful search.
    """
    run_id = run_id or make_run_id()
    print(f"[Web Collector] Run ID: {run_id}")
    print(f"  Configured {len(SEARCH_CONFIG)} overseas English search queries")

    config_path = base_dir / "data" / "raw" / f"{run_id}_search_plan.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    with open(config_path, "w") as f:
        json.dump(SEARCH_CONFIG, f, indent=2)
    print(f"  Search plan saved to {config_path}")

    print(f"  Web source: {mode} (a plan alone is not a completed search)")

    attempts = [{"method": mode}]
    if mode == "none":
        _status("skipped", error="web source disabled", attempts=attempts)
        return []
    if mode == "file":
        if not search_results_file:
            _status("skipped", error="--search-results-file is required for web-source=file", attempts=attempts)
            return []
        try:
            results, errors = _read_search_results(search_results_file)
        except FileNotFoundError:
            _status("failed", error=f"search results file not found: {search_results_file}", attempts=attempts)
            return []
        save_web_results(base_dir, results, run_id=run_id)
        error = "; ".join(errors[:3]) or None
        status = "partial" if results and errors else "success" if results else "failed" if errors else "empty"
        _status(status, len(results), error=error, attempts=attempts)
        return results
    if mode == "last30days" or mode == "auto":
        try:
            results, error = _run_last30days(base_dir, run_id, days)
        except OSError as exc:
            results, error = [], str(exc)
        if error:
            # An unavailable/failed adapter is a skipped web source, never a search success.
            _status("skipped" if mode == "auto" else "failed", error=error, attempts=attempts)
            return []
        if results:
            save_web_results(base_dir, results, run_id=run_id)
        _status("success" if results else "empty", len(results), attempts=attempts)
        return results
    raise ValueError(f"Unsupported web source: {mode}")


def save_web_results(base_dir, results, run_id=None):
    """Save web search results (called by orchestrator or external agent)."""
    from shared import save_jsonl, make_run_id, compute_content_hash, now_iso

    run_id = run_id or make_run_id()
    out_path = base_dir / "data" / "raw" / f"{run_id}_websearch.jsonl"

    # Normalize results
    mentions = []
    for r in results:
        if isinstance(r, dict) and r.get("url"):
            title = r.get("title", "")
            snippet = r.get("snippet", "") or r.get("content", "")
            author_name = r.get("author") or r.get("creator") or r.get("channel") or ""
            author_profile_url = (
                r.get("author_profile_url")
                or r.get("profile_url")
                or r.get("author_url")
                or r.get("channel_url")
                or ""
            )
            mentions.append({
                "run_id": run_id,
                "source": "web",
                "platform": r.get("platform", "web_search"),
                "query": r.get("query", ""),
                "source_url": r.get("url", ""),
                "title": title,
                "content_excerpt": snippet[:400],
                "published_at": r.get("date", ""),
                "captured_at": now_iso(),
                "author_name": author_name,
                "author_handle": r.get("author_handle") or r.get("handle") or "",
                "author_profile_url": author_profile_url,
                "author_hash": compute_content_hash(str(author_name))[:8] if author_name else "",
                "content_hash": compute_content_hash(title, snippet),
                "brand_scope": r.get("brand_scope", "lumos"),
                "product": "unknown",
                "topic": "other",
                "sentiment": "neutral",
                "severity": "low",
                "confidence": "medium" if len(snippet) > 50 else "low",
                "score": r.get("score", 0),
                "num_comments": r.get("num_comments", 0),
                "action_owner": "none",
                "action_status": "new",
                "source_provenance": r.get("source_provenance", {}),
            })

    save_jsonl(mentions, out_path)
    print(f"  Saved {len(mentions)} web mentions to {out_path}")
    return out_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Collect web mentions from an explicit source.")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--web-source", choices=("auto", "last30days", "file", "none"), default="none")
    parser.add_argument("--search-results-file")
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    base_dir = setup_base_dir()
    collect(base_dir, mode=args.web_source, search_results_file=args.search_results_file, days=args.days)

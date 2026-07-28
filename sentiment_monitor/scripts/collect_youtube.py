#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - YouTube Collector
Searches YouTube for Lumos-related videos using the Data API v3.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone, timedelta

import requests

from shared import setup_base_dir, load_env, make_run_id, now_iso, compute_content_hash, save_jsonl

# ── Config ──────────────────────────────────────────────────
SEARCH_QUERIES = [
    # Lumos 自有产品
    "Lumos helmet review",
    "Lumos Ultra smart helmet",
    "Lumos Nyxel bike helmet",
    "Lumos helmet turn signal",
    "Lumos vs smart helmet comparison",
    "Lumos ebike helmet",
    "Lumos Firefly bike light review",
    "smart helmet with brake light review",
    # 儿童头盔 / Kids Helmet
    "Lumos Nyxel kids helmet review",
    "Lumos kids bike helmet",
    "best kids bike helmet smart",
    "kids helmet with lights review",
    "Snapix helmet kids review",
    # 品类趋势
    "best smart bike helmet 2026",
    # 竞品监控
    "Sena helmet review",
    "Thousand helmet review",
    "Abus cycling helmet review",
    "woom helmet kids review",
    "smart helmet comparison 2026",
    "best bike helmet with lights 2026",
]

MAX_RESULTS_PER_QUERY = 10
YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3"
DEFAULT_DAYS = 8
DEFAULT_QUOTA_BUDGET = 9000

_LAST_COLLECTION_STATUS = {}
_COLLECTION_ERRORS = []


# ── Connectivity ────────────────────────────────────────────

def check_youtube_reachable():
    try:
        resp = requests.get("https://www.googleapis.com/discovery/v1/apis", timeout=10)
        return resp.status_code < 500
    except Exception:
        return False


# ── YouTube API ─────────────────────────────────────────────

def search_videos(api_key, query, max_results=10, published_after=None, timeout=15):
    url = f"{YOUTUBE_API_URL}/search"
    params = {
        "part": "snippet", "q": query, "type": "video",
        "maxResults": max_results, "order": "date",
        "relevanceLanguage": "en", "regionCode": "US",
    }
    if published_after:
        params["publishedAfter"] = published_after
    try:
        resp = requests.get(url, params={**params, "key": api_key}, timeout=timeout)
        if resp.status_code == 403:
            error = "YouTube API quota exceeded or key invalid"
            _COLLECTION_ERRORS.append(error)
            print(f"  [ERROR] {error}", file=sys.stderr)
            return []
        resp.raise_for_status()
        return resp.json().get("items", [])
    except requests.exceptions.Timeout:
        _COLLECTION_ERRORS.append(f"YouTube search timed out: {query}")
        print(f"  [TIMEOUT] YouTube search '{query}'", file=sys.stderr)
        return []
    except requests.exceptions.HTTPError as e:
        reason = ""
        try:
            reason = e.response.json().get("error", {}).get("message", "")
        except Exception:
            reason = str(e)
        error = f"YouTube search '{query}': {reason[:160]}"
        _COLLECTION_ERRORS.append(error)
        print(f"  [ERROR] {error}", file=sys.stderr)
        return []
    except Exception as e:
        error = f"YouTube search '{query}': {type(e).__name__}: {str(e)[:160]}"
        _COLLECTION_ERRORS.append(error)
        print(f"  [ERROR] {error}", file=sys.stderr)
        return []


def get_video_stats(api_key, video_id, timeout=10):
    url = f"{YOUTUBE_API_URL}/videos"
    params = {"part": "statistics", "id": video_id}
    try:
        resp = requests.get(url, params={**params, "key": api_key}, timeout=timeout)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        return items[0].get("statistics", {}) if items else {}
    except Exception as exc:
        _COLLECTION_ERRORS.append(f"YouTube statistics failed for {video_id}: {str(exc)[:160]}")
        return {}


def get_video_comments(api_key, video_id, max_results=20, timeout=10):
    url = f"{YOUTUBE_API_URL}/commentThreads"
    params = {"part": "snippet", "videoId": video_id, "maxResults": max_results, "order": "relevance"}
    try:
        resp = requests.get(url, params={**params, "key": api_key}, timeout=timeout)
        resp.raise_for_status()
        return resp.json().get("items", [])
    except Exception as exc:
        _COLLECTION_ERRORS.append(f"YouTube comments failed for {video_id}: {str(exc)[:160]}")
        return []


# ── Mention Extraction ─────────────────────────────────────

def _competitor_terms(base_dir):
    """Load configured competitor names and search terms without hard-coding scope."""
    terms = set()
    if not base_dir:
        return terms
    try:
        with open(base_dir / "data" / "competitors.json", encoding="utf-8") as handle:
            competitors = json.load(handle).get("competitors", {})
        for key, config in competitors.items():
            terms.add(key.lower())
            terms.add(str(config.get("brand_name", "")).lower())
            for keyword in config.get("search_keywords", {}).get("en", []):
                terms.add(keyword.lower())
    except (OSError, ValueError, TypeError):
        pass
    return {term for term in terms if term}


def classify_brand_scope(query_used, combined_text, base_dir=None):
    """Classify from the query and result text, with configured competitors first-class."""
    evidence = f"{query_used} {combined_text}".lower()
    if any(term in evidence for term in ("lumos", "ridelumos", "snapix")):
        return "lumos"
    if any(term in evidence for term in _competitor_terms(base_dir)):
        return "competitor"
    return "category"


def extract_mention(item, query_used, run_id, base_dir=None):
    """Extract a standardized mention from a YouTube video item.
    Only does product mapping; final sentiment/topic/severity done by score_mentions.py.
    """
    snippet = item.get("snippet", {})
    video_id = item.get("id", {}).get("videoId", "")
    video_url = f"https://www.youtube.com/watch?v={video_id}" if video_id else ""

    title = snippet.get("title", "")
    description = (snippet.get("description") or "")[:500]
    combined_text = (title + " " + description).lower()

    # Product detection
    product = "unknown"
    for prod, keywords in [
        ("Ultra", ["ultra"]), ("Nyxel", ["nyxel"]),
        ("Firefly", ["firefly"]), ("Remote", ["remote"]),
        ("Kickstart", ["kickstart"]), ("Matrix", ["matrix"]),
    ]:
        if any(k in combined_text for k in keywords):
            product = prod
            break

    content = title
    if description:
        content += "\n" + description

    channel_id = str(snippet.get("channelId", "") or "").strip()
    channel_title = str(snippet.get("channelTitle", "") or "").strip()
    return {
        "run_id": run_id,
        "source": "youtube",
        "platform": "youtube",
        "query": query_used,
        "source_url": video_url,
        "title": title,
        "content_excerpt": description[:300],
        "published_at": snippet.get("publishedAt", ""),
        "captured_at": now_iso(),
        "author_name": channel_title,
        "author_id": channel_id,
        "author_profile_url": f"https://www.youtube.com/channel/{channel_id}" if channel_id else "",
        "author_hash": compute_content_hash(channel_id)[:8],
        "content_hash": compute_content_hash(content),
        "brand_scope": classify_brand_scope(query_used, combined_text, base_dir),
        "product": product,
        "topic": "other",
        "sentiment": "neutral",
        "severity": "low",
        "confidence": "medium",
        "score": 0,
        "num_comments": 0,
        "action_owner": "none",
        "action_status": "new",
    }


# ── Main Collection ────────────────────────────────────────

def get_last_collection_status():
    return dict(_LAST_COLLECTION_STATUS)


def collect(base_dir, days=DEFAULT_DAYS, run_id=None):
    global _LAST_COLLECTION_STATUS, _COLLECTION_ERRORS
    load_env(base_dir)
    api_key = os.environ.get("YOUTUBE_API_KEY", "")
    run_id = run_id or make_run_id()
    _LAST_COLLECTION_STATUS = {
        "attempts": [], "status": "running", "fresh_count": 0,
        "last_success_at": None, "error": None,
    }
    _COLLECTION_ERRORS = []
    print(f"[YouTube Collector] Run ID: {run_id}")

    if not api_key or api_key == "your_youtube_api_key":
        print("[WARN] YouTube API key not configured. Set YOUTUBE_API_KEY in .env")
        print("[INFO] Get a key at: https://console.cloud.google.com/apis/credentials")
        print("[INFO] Skipping YouTube collection.")
        _LAST_COLLECTION_STATUS.update(status="skipped", error="YOUTUBE_API_KEY is not configured")
        return []

    if not check_youtube_reachable():
        print("[WARN] YouTube API not reachable. Skipping gracefully.")
        _LAST_COLLECTION_STATUS.update(status="failed", error="YouTube API is not reachable")
        return []

    published_after = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    all_mentions = []
    total_quota = 0
    quota_budget = int(os.environ.get("YOUTUBE_QUOTA_BUDGET", DEFAULT_QUOTA_BUDGET))

    for query in SEARCH_QUERIES:
        print(f"  Searching YouTube: '{query}'")
        _LAST_COLLECTION_STATUS["attempts"].append({"method": "youtube_search", "query": query})
        errors_before = len(_COLLECTION_ERRORS)
        videos = search_videos(api_key, query, MAX_RESULTS_PER_QUERY, published_after, timeout=15)
        had_errors = len(_COLLECTION_ERRORS) > errors_before
        _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = (
            "partial" if videos and had_errors else "success" if videos else "failed" if had_errors else "empty"
        )
        total_quota += 100

        for video in videos:
            mention = extract_mention(video, query, run_id, base_dir)
            video_id = video.get("id", {}).get("videoId", "")
            if video_id:
                stats = get_video_stats(api_key, video_id, timeout=10)
                total_quota += 1
                mention["score"] = int(stats.get("viewCount", 0))
                mention["num_comments"] = int(stats.get("commentCount", 0))

                # Search requests cost 100 quota units; commentThreads costs 1. The
                # old <80 check was unreachable after the first search request.
                if mention["num_comments"] > 5 and total_quota + 1 <= quota_budget:
                    comments = get_video_comments(api_key, video_id, 10, timeout=10)
                    total_quota += 1
                    if comments:
                        mention["comment_snippets"] = [
                            c.get("snippet", {}).get("topLevelComment", {}).get("snippet", {}).get("textDisplay", "")[:200]
                            for c in comments
                        ][:5]
            all_mentions.append(mention)

    print(f"  Collected {len(all_mentions)} videos using ~{total_quota} quota units")

    out_path = base_dir / "data" / "raw" / f"{run_id}_youtube.jsonl"
    save_jsonl(all_mentions, out_path)
    print(f"  Saved to {out_path}")
    final_status = (
        "partial" if all_mentions and _COLLECTION_ERRORS
        else "success" if all_mentions
        else "failed" if _COLLECTION_ERRORS
        else "empty"
    )
    _LAST_COLLECTION_STATUS.update(
        status=final_status,
        fresh_count=len(all_mentions),
        last_success_at=now_iso() if all_mentions else None,
        error="; ".join(_COLLECTION_ERRORS[:3]) or None,
    )
    return all_mentions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Collect recent Lumos YouTube mentions.")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    base_dir = setup_base_dir()
    collect(base_dir, days=args.days)

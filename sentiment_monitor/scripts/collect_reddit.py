#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Reddit Collector (OAuth + Arctic Shift Fallback)
Collects mentions of Lumos and competitors from specified subreddits.

Config: set REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET, REDDIT_USER_AGENT in .env
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import urlencode

import requests

from shared import setup_base_dir, load_env, make_run_id, now_iso, compute_content_hash, save_jsonl

# ── Config ──────────────────────────────────────────────────
SUBREDDITS = [
    "cycling", "bikecommuting", "ebikes", "whichbike",
    "bicycling", "CyclingFashion", "MTB", "bikewrench",
    "Parenting", "daddit", "mommit",
]

LUMOS_KEYWORDS = [
    "lumos", "ridelumos", "lumos ultra", "lumos nyxel",
    "lumos kickstart", "lumos matrix", "lumos firefly",
    "lumos helmet", "lumos remote", "lumos bike",
]

KIDS_KEYWORDS = [
    "lumos nyxel kids", "lumos kids helmet", "snapix",
    "kids smart helmet", "kids bike helmet", "toddler helmet",
    "child bike helmet", "best kids helmet",
]

COMPETITOR_KEYWORDS = [
    "sena helmet", "sena r1", "sena smart helmet",
    "thousand helmet", "thousand chapter", "thousand bike helmet",
    "abus helmet", "abus cycling", "abus mips",
    "woom helmet", "woom ready", "woom kids helmet",
]

CATEGORY_KEYWORDS = [
    "smart helmet", "smart bike helmet", "best bike helmet",
    "bike helmet with light", "cycling helmet review",
]

SEARCH_QUERIES = {
    "lumos": LUMOS_KEYWORDS,
    "kids": KIDS_KEYWORDS,
    "competitor": COMPETITOR_KEYWORDS,
    "category": CATEGORY_KEYWORDS,
}

ARCTIC_SHIFT_BASE_URL = "https://arctic-shift.photon-reddit.com/api"
DEFAULT_DAYS = 7

_LAST_COLLECTION_STATUS = {}
_COLLECTION_DIAGNOSTICS = {
    "arctic_errors": [],
    "successful_attempts": 0,
    "rate_limited": False,
    "budget_exhausted": False,
}


# ── Connectivity check ─────────────────────────────────────

def check_reddit_reachable():
    """Quick check if Reddit is reachable from this environment."""
    try:
        r = requests.get("https://www.reddit.com/", headers={"User-Agent": "LumosSentimentBot/1.0"}, timeout=10)
        reddit_ok = r.status_code < 500
    except Exception:
        reddit_ok = False
    try:
        r = requests.get("https://oauth.reddit.com/", headers={"User-Agent": "LumosSentimentBot/1.0"}, timeout=10)
        oauth_ok = r.status_code < 500
    except Exception:
        oauth_ok = False
    return {"reddit": reddit_ok, "oauth": oauth_ok}


# ── OAuth ───────────────────────────────────────────────────

def get_reddit_token(client_id, client_secret, user_agent, timeout=15):
    auth = requests.auth.HTTPBasicAuth(client_id, client_secret)
    headers = {"User-Agent": user_agent}
    data = {"grant_type": "client_credentials"}
    resp = requests.post(
        "https://www.reddit.com/api/v1/access_token",
        auth=auth, headers=headers, data=data, timeout=timeout
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def search_subreddit(token, user_agent, subreddit, query, limit=25, timeout=15):
    url = f"https://oauth.reddit.com/r/{subreddit}/search.json"
    headers = {"Authorization": f"Bearer {token}", "User-Agent": user_agent}
    params = {
        "q": query, "restrict_sr": True, "sort": "new",
        "t": "week", "limit": min(limit, 100),
    }
    try:
        resp = requests.get(url, headers=headers, params=params, timeout=timeout)
        resp.raise_for_status()
        return resp.json().get("data", {}).get("children", [])
    except requests.exceptions.Timeout:
        print(f"  [TIMEOUT] r/{subreddit} '{query}' ({timeout}s)", file=sys.stderr)
        return []
    except requests.exceptions.ConnectionError as e:
        print(f"  [NETWORK] r/{subreddit} '{query}': {e}", file=sys.stderr)
        return []
    except Exception as e:
        print(f"  [ERROR] r/{subreddit} '{query}': {e}", file=sys.stderr)
        return []


# ── Mention Extraction ─────────────────────────────────────

def extract_mention(post, query_used, brand_scope, run_id):
    """
    Extract a standardized mention from a Reddit post.
    Only processes text-based classification; final scoring done by score_mentions.py.
    Uses lightweight keyword detection for product mapping only.
    """
    data = post.get("data", {})
    title = data.get("title", "")
    selftext = (data.get("selftext") or "")[:500]

    # Product detection
    product = "unknown"
    for prod_name, kw in [
        ("Ultra", ["ultra"]), ("Nyxel", ["nyxel"]),
        ("Firefly", ["firefly"]), ("Remote", ["remote"]),
        ("Kickstart", ["kickstart"]), ("Matrix", ["matrix"]),
    ]:
        if any(k in (title + " " + selftext).lower() for k in kw):
            product = prod_name
            break

    permalink = data.get("permalink", "")
    url = f"https://www.reddit.com{permalink}" if permalink else data.get("url", "")
    created_utc = data.get("created_utc", 0)
    published = datetime.fromtimestamp(created_utc, tz=timezone.utc).isoformat() if created_utc else ""

    content = title
    if selftext:
        content += "\n" + selftext

    return {
        "run_id": run_id,
        "source": "reddit",
        "platform": f"r/{data.get('subreddit', 'unknown')}",
        "query": query_used,
        "source_url": url,
        "title": title,
        "content_excerpt": selftext[:300] if selftext else "",
        "published_at": published,
        "captured_at": now_iso(),
        "author_hash": compute_content_hash(str(data.get("author", "")))[:8],
        "content_hash": compute_content_hash(content),
        "brand_scope": brand_scope,
        "product": product,
        "topic": "other",
        "sentiment": "neutral",
        "severity": "low",
        "confidence": "high" if selftext else "medium",
        "score": data.get("score", 0),
        "num_comments": data.get("num_comments", 0),
        "action_owner": "none",
        "action_status": "new",
        "collector": "reddit_oauth",
    }


# ── Arctic Shift fallback ───────────────────────────────────

def arctic_post_to_child(post):
    return {"data": post}


def search_arctic_shift_posts(subreddit, query, field="query", limit=10, timeout=12):
    params = {
        "subreddit": subreddit, field: query,
        "limit": min(limit, 100), "sort": "desc",
    }
    url = f"{ARCTIC_SHIFT_BASE_URL}/posts/search?{urlencode(params)}"
    try:
        resp = requests.get(
            url, headers={"User-Agent": "LumosSentimentBot/1.0 ArcticShift"},
            timeout=timeout,
        )
        if resp.status_code == 429:
            _COLLECTION_DIAGNOSTICS["rate_limited"] = True
            _COLLECTION_DIAGNOSTICS["arctic_errors"].append("Arctic Shift rate limited (HTTP 429)")
            return []
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("error"):
            _COLLECTION_DIAGNOSTICS["arctic_errors"].append(str(payload.get("error")))
            print(f"    [ARCTIC] r/{subreddit} '{query}': {payload.get('error')}", file=sys.stderr)
            return []
        return payload.get("data") or []
    except requests.exceptions.Timeout:
        _COLLECTION_DIAGNOSTICS["arctic_errors"].append("Arctic Shift request timed out")
        print(f"    [ARCTIC TIMEOUT] r/{subreddit} '{query}'", file=sys.stderr)
        return []
    except Exception as e:
        _COLLECTION_DIAGNOSTICS["arctic_errors"].append(f"Arctic Shift: {e}")
        print(f"    [ARCTIC ERROR] r/{subreddit} '{query}': {e}", file=sys.stderr)
        return []


def collect_arctic_shift(base_dir, reason="fallback", days=DEFAULT_DAYS, run_id=None, deadline=None):
    print(f"[Arctic Shift] Starting Reddit fallback ({reason})")
    run_id = run_id or make_run_id()
    all_mentions = []
    seen = set()
    per_query_limit = int(os.environ.get("ARCTIC_SHIFT_LIMIT", "5"))
    delay = float(os.environ.get("ARCTIC_SHIFT_DELAY_SECONDS", "0.3"))
    # Only use most relevant subreddits + parenting for kids queries
    priority_subreddits = ["cycling", "bikecommuting", "ebikes", "bicycling"]
    kids_subreddits = ["Parenting", "daddit", "bicycling"]

    for subreddit in SUBREDDITS:
        if deadline is not None and time.monotonic() >= deadline:
            _COLLECTION_DIAGNOSTICS["budget_exhausted"] = True
            _COLLECTION_DIAGNOSTICS["arctic_errors"].append("Reddit collection time budget exhausted")
            break
        if _COLLECTION_DIAGNOSTICS.get("rate_limited"):
            break
        # Use only title field to reduce requests by 50%, skip selftext
        queries_to_check = SEARCH_QUERIES
        if subreddit in kids_subreddits:
            queries_to_check = {"kids": KIDS_KEYWORDS}
        elif subreddit not in priority_subreddits:
            # Skip low-value subreddits for speed
            print(f"  [ARCTIC] Skipping r/{subreddit} (low priority)")
            continue
        print(f"  [ARCTIC] Searching r/{subreddit}...")
        for scope, keywords in queries_to_check.items():
            for keyword in keywords[:2]:  # Top 2 keywords per group
                remaining = deadline - time.monotonic() if deadline is not None else 12
                if remaining <= 0:
                    _COLLECTION_DIAGNOSTICS["budget_exhausted"] = True
                    break
                posts = search_arctic_shift_posts(
                    subreddit=subreddit, query=keyword, field="query",
                    limit=per_query_limit,
                    timeout=max(1, min(12, remaining)),
                )
                for post in posts:
                    post_id = post.get("id") or post.get("permalink")
                    dedup_key = f"{post_id}:{keyword}"
                    if not post_id or dedup_key in seen:
                        continue
                    seen.add(dedup_key)
                    mention = extract_mention(arctic_post_to_child(post), keyword, scope, run_id)
                    if not _is_within_window(mention, days):
                        continue
                    mention["confidence"] = "medium"
                    mention["collector"] = "arctic_shift"
                    all_mentions.append(mention)
                if _COLLECTION_DIAGNOSTICS.get("rate_limited"):
                    break
                if deadline is None or time.monotonic() + delay < deadline:
                    time.sleep(delay)
            if _COLLECTION_DIAGNOSTICS.get("rate_limited") or _COLLECTION_DIAGNOSTICS.get("budget_exhausted"):
                break

    out_path = base_dir / "data" / "raw" / f"{run_id}_reddit_arctic_shift.jsonl"
    save_jsonl(all_mentions, out_path)
    print(f"[Arctic Shift] Saved {len(all_mentions)} mentions to {out_path}")
    return all_mentions


# ── Unauthenticated Fallback ────────────────────────────────

def collect_unauthenticated(base_dir, user_agent, days=DEFAULT_DAYS, run_id=None, deadline=None):
    """Fallback: unauthenticated .json access with per-subreddit dedup."""
    run_id = run_id or make_run_id()
    all_mentions = []
    seen = set()
    headers = {"User-Agent": user_agent}
    consecutive_failures = 0

    for subreddit in SUBREDDITS:
        if deadline is not None and time.monotonic() >= deadline:
            _COLLECTION_DIAGNOSTICS["budget_exhausted"] = True
            break
        if consecutive_failures >= 2:
            print(f"  [SKIP] Too many failures, stopping unauth collection")
            break
        print(f"  [UNAUTH] Searching r/{subreddit}...")
        for scope, keywords in SEARCH_QUERIES.items():
            for keyword in keywords[:2]:
                remaining = deadline - time.monotonic() if deadline is not None else 10
                if remaining <= 0:
                    _COLLECTION_DIAGNOSTICS["budget_exhausted"] = True
                    break
                url = f"https://www.reddit.com/r/{subreddit}/search.json"
                params = {"q": keyword, "restrict_sr": "on", "sort": "new", "t": "week", "limit": 25}
                try:
                    resp = requests.get(
                        url,
                        headers=headers,
                        params=params,
                        timeout=max(1, min(10, remaining)),
                    )
                    if resp.status_code == 429:
                        retry_after = min(float(resp.headers.get("Retry-After", "1") or 1), 3.0)
                        _COLLECTION_DIAGNOSTICS["rate_limited"] = True
                        _COLLECTION_DIAGNOSTICS["arctic_errors"].append(
                            f"Unauthenticated Reddit rate limited (retry-after {retry_after:g}s)"
                        )
                        print("    [RATE LIMITED] Stopping unauthenticated fallback")
                        break
                    resp.raise_for_status()
                    children = resp.json().get("data", {}).get("children", [])
                    consecutive_failures = 0
                    for child in children:
                        post = child.get("data", {})
                        permalink = post.get("permalink", "")
                        dedup_key = f"unauth:{permalink}:{keyword}"
                        if not permalink or dedup_key in seen:
                            continue
                        seen.add(dedup_key)
                        mention = extract_mention(child, keyword, scope, run_id)
                        if not _is_within_window(mention, days):
                            continue
                        mention["confidence"] = "medium"
                        mention["collector"] = "reddit_unauth"
                        all_mentions.append(mention)
                except requests.exceptions.Timeout:
                    _COLLECTION_DIAGNOSTICS["arctic_errors"].append(
                        f"Unauthenticated Reddit timed out: r/{subreddit} {keyword}"
                    )
                    print(f"    [TIMEOUT] r/{subreddit} '{keyword}'")
                    consecutive_failures += 1
                except requests.exceptions.ConnectionError:
                    _COLLECTION_DIAGNOSTICS["arctic_errors"].append(
                        f"Unauthenticated Reddit network failure: r/{subreddit} {keyword}"
                    )
                    print(f"    [NETWORK] r/{subreddit} '{keyword}'")
                    consecutive_failures += 1
                except Exception as e:
                    _COLLECTION_DIAGNOSTICS["arctic_errors"].append(f"Unauthenticated Reddit: {e}")
                    print(f"    [ERROR] r/{subreddit} '{keyword}': {e}", file=sys.stderr)
                    consecutive_failures += 1
                if _COLLECTION_DIAGNOSTICS.get("rate_limited"):
                    break
                if deadline is None or time.monotonic() + 0.25 < deadline:
                    time.sleep(0.25)
            if _COLLECTION_DIAGNOSTICS.get("rate_limited") or _COLLECTION_DIAGNOSTICS.get("budget_exhausted"):
                break

    out_path = base_dir / "data" / "raw" / f"{run_id}_reddit.jsonl"
    save_jsonl(all_mentions, out_path)
    print(f"  [UNAUTH] Saved {len(all_mentions)} mentions to {out_path}")
    return all_mentions


# ── OAuth Main Collection ──────────────────────────────────

def _collect_oauth(token, user_agent, base_dir):
    run_id = make_run_id()
    all_mentions = []
    seen = set()
    total_requests = 0
    consecutive_failures = 0

    for subreddit in SUBREDDITS:
        if consecutive_failures >= 2:
            print(f"  [SKIP] Too many consecutive failures, stopping")
            break
        print(f"  Searching r/{subreddit}...")
        sub_failures = 0
        for scope, keywords in SEARCH_QUERIES.items():
            for keyword in keywords[:3]:
                children = search_subreddit(token, user_agent, subreddit, keyword, timeout=15)
                total_requests += 1
                if children:
                    for child in children:
                        post = child.get("data", {})
                        permalink = post.get("permalink", "")
                        dedup_key = f"oauth:{permalink}:{keyword}"
                        if not permalink or dedup_key in seen:
                            continue
                        seen.add(dedup_key)
                        mention = extract_mention(child, keyword, scope, run_id)
                        all_mentions.append(mention)
                    consecutive_failures = 0
                    sub_failures = 0
                else:
                    sub_failures += 1
                time.sleep(0.5)
            if sub_failures >= 5:
                print(f"    Too many failures in r/{subreddit}, moving on")
                break
            time.sleep(1)

    print(f"  Collected {len(all_mentions)} mentions from {total_requests} requests")
    out_path = base_dir / "data" / "raw" / f"{run_id}_reddit.jsonl"
    save_jsonl(all_mentions, out_path)
    print(f"  Saved to {out_path}")
    return all_mentions


# ── Main Collect ───────────────────────────────────────────

def _is_within_window(mention, days):
    published_at = mention.get("published_at")
    if not published_at:
        return True
    try:
        published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    except ValueError:
        return True
    return published >= datetime.now(timezone.utc) - timedelta(days=days)

def get_last_collection_status():
    return dict(_LAST_COLLECTION_STATUS)


def collect(base_dir, days=DEFAULT_DAYS, run_id=None):
    """
    Main collection entry point.
    Arctic Shift is the primary path (Reddit API v1 deprecated, OAuth app registration blocked).
    Unauthenticated .json remains as backup if Arctic Shift is down.
    """
    global _LAST_COLLECTION_STATUS, _COLLECTION_DIAGNOSTICS
    run_id = run_id or make_run_id()
    _LAST_COLLECTION_STATUS = {
        "attempts": [], "status": "running", "fresh_count": 0,
        "last_success_at": None, "error": None,
    }
    _COLLECTION_DIAGNOSTICS = {
        "arctic_errors": [],
        "successful_attempts": 0,
        "rate_limited": False,
        "budget_exhausted": False,
    }
    collection_budget = max(5.0, float(os.environ.get("REDDIT_COLLECTION_BUDGET_SECONDS", "35")))
    deadline = time.monotonic() + collection_budget
    print(f"[Reddit Collector] Run ID: {run_id}")
    print("[Reddit Collector] Primary: Arctic Shift public archive")
    print("[Reddit Collector] Note: Reddit OAuth v1 API apps are no longer available for new accounts.")

    # Primary: Arctic Shift
    try:
        _LAST_COLLECTION_STATUS["attempts"].append({"method": "arctic_shift"})
        errors_before = len(_COLLECTION_DIAGNOSTICS["arctic_errors"])
        mentions = collect_arctic_shift(
            base_dir,
            reason="primary",
            days=days,
            run_id=run_id,
            deadline=deadline,
        )
        had_errors = len(_COLLECTION_DIAGNOSTICS["arctic_errors"]) > errors_before
        if not had_errors:
            _COLLECTION_DIAGNOSTICS["successful_attempts"] += 1
        if mentions:
            status = "partial" if had_errors else "success"
            error = "; ".join(_COLLECTION_DIAGNOSTICS["arctic_errors"][:3]) or None
            _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = status
            _LAST_COLLECTION_STATUS.update(
                status=status, fresh_count=len(mentions), last_success_at=now_iso(), error=error
            )
            return mentions
        _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = "failed" if had_errors else "empty"
    except Exception as e:
        _COLLECTION_DIAGNOSTICS["arctic_errors"].append(f"Arctic Shift: {e}")
        _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = "failed"
        _LAST_COLLECTION_STATUS["attempts"][-1]["error"] = str(e)
        print(f"[Reddit Collector] Arctic Shift failed: {e}")

    # Fallback: unauthenticated .json
    if time.monotonic() >= deadline:
        _LAST_COLLECTION_STATUS.update(
            status="failed",
            error="Reddit collection time budget exhausted before fallback",
        )
        return []
    print("[Reddit Collector] Falling back to unauthenticated .json access...")
    user_agent = "LumosSentimentBot/1.0"
    try:
        _LAST_COLLECTION_STATUS["attempts"].append({"method": "reddit_unauthenticated"})
        errors_before = len(_COLLECTION_DIAGNOSTICS["arctic_errors"])
        mentions = collect_unauthenticated(
            base_dir,
            user_agent,
            days=days,
            run_id=run_id,
            deadline=deadline,
        )
        had_errors = len(_COLLECTION_DIAGNOSTICS["arctic_errors"]) > errors_before
        if not had_errors:
            _COLLECTION_DIAGNOSTICS["successful_attempts"] += 1
        if mentions:
            status = "partial" if had_errors else "success"
            error = "; ".join(_COLLECTION_DIAGNOSTICS["arctic_errors"][:3]) or None
            _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = status
            _LAST_COLLECTION_STATUS.update(
                status=status, fresh_count=len(mentions), last_success_at=now_iso(), error=error
            )
            return mentions
        _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = "failed" if had_errors else "empty"
    except Exception as e:
        _COLLECTION_DIAGNOSTICS["arctic_errors"].append(f"Unauthenticated Reddit: {e}")
        _LAST_COLLECTION_STATUS["attempts"][-1]["status"] = "failed"
        _LAST_COLLECTION_STATUS["attempts"][-1]["error"] = str(e)
        print(f"[Reddit Collector] Unauth fallback failed: {e}")

    print("[Reddit Collector] All methods failed. Returning empty result.")
    errors = _COLLECTION_DIAGNOSTICS["arctic_errors"]
    _LAST_COLLECTION_STATUS.update(
        status="failed" if errors and not _COLLECTION_DIAGNOSTICS["successful_attempts"] else "empty",
        error="; ".join(errors[:3]) or None,
    )
    return []


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Collect recent Lumos Reddit mentions.")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    args = parser.parse_args()
    if args.days < 1:
        parser.error("--days must be at least 1")
    base_dir = setup_base_dir()
    collect(base_dir, days=args.days)

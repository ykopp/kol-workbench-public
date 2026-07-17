#!/usr/bin/env python3
"""
Lumos Competitor Website Monitor
Scrapes competitor independent websites for:
  1. Product price changes
  2. Promotions & discounts
  3. News & blog count + summaries
  4. Google search volume trends (pytrends, best-effort)
  5. PR/press release mentions (web search)
  6. Instagram / TikTok activity (Scrapling, best-effort)

Outputs: JSONL raw data + integrated into biweekly report.
"""

import json
import os
import sys
import re
import time
from datetime import datetime
from pathlib import Path

import requests

from shared import setup_base_dir, load_env, make_run_id, now_iso, save_jsonl

# ── Competitor website config ──────────────────────────────

WEBSITE_PAGES = {
    "sena": {
        "homepage": "https://www.sena.com",
        "product_pages": [
            "https://www.sena.com/product/r1-evo",
            "https://www.sena.com/product/stryker",
        ],
        "news_url": "https://www.sena.com/news/",
        "blog_url": "",
    },
    "thousand": {
        "homepage": "https://www.explorethousand.com",
        "product_pages": [
            "https://www.explorethousand.com/collections/bike-helmets",
        ],
        "news_url": "https://www.explorethousand.com/blogs/journal",
        "blog_url": "https://www.explorethousand.com/blogs/journal",
    },
    "abus": {
        "homepage": "https://www.abus.com",
        "product_pages": [
            "https://www.abus.com/int/Mobile-Security/Bike-Helmets",
        ],
        "news_url": "https://www.abus.com/int/News",
        "blog_url": "",
    },
    "woom": {
        "homepage": "https://woom.com",
        "product_pages": [
            "https://woom.com/en_US/products/woom-ready-kids-helmet",
        ],
        "news_url": "https://woom.com/en_US/blog",
        "blog_url": "https://woom.com/en_US/blog",
    },
}

# Price patterns (USD / EUR)
PRICE_PATTERN = re.compile(r'[\$\€\£]\s*(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)')
DISCOUNT_KEYWORDS = [
    r'sale\b', r'discount\b', r'\d{1,2}%\s*off', r'save\s+\d{1,2}%',
    r'clearance\b', r'promo\b', r'coupon\b', r'bundle\b',
    r'limited\s+time', r'flash\s+sale', r'deal\b', r'offer\b',
]

HEADERS = {
    "User-Agent": "LumosCompetitorMonitor/1.0 (market research; contact@ridelumos.com)",
    "Accept": "text/html,application/xhtml+xml",
}


# ── HTTP fetch (graceful) ─────────────────────────────────

def fetch_page(url, timeout=15):
    """Fetch a page with error handling. Returns (html_text, status_code)."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        return resp.text, resp.status_code
    except requests.exceptions.Timeout:
        return "", -1
    except requests.exceptions.ConnectionError:
        return "", -2
    except Exception as e:
        return "", -3


def extract_prices(html):
    """Extract price mentions from HTML."""
    prices = PRICE_PATTERN.findall(html)
    return list(set(prices))[:10]


def extract_discounts(html):
    """Detect discount/promotion language in HTML."""
    lower = html.lower()
    found = []
    for kw in DISCOUNT_KEYWORDS:
        matches = re.findall(kw, lower)
        if matches:
            found.append(matches[0] if isinstance(matches[0], str) else kw.strip('\\b'))
    return list(set(found))[:8]


def count_articles(html):
    """Count news/blog article links."""
    links = re.findall(r'<a\s[^>]*href=["\']([^"\']+(?:blog|news|article|press)[^"\']*)["\']', html, re.I)
    return len(set(links))


def extract_article_summaries(html, max_items=5):
    """Extract article titles and first sentences from blog/news pages."""
    titles = re.findall(r'<(?:h[1-4]|a)[^>]*>(.{10,120})</(?:h[1-4]|a)>', html)
    summaries = [t.strip()[:100] for t in titles if len(t.strip()) > 10]
    return summaries[:max_items]


# ── pytrends (Google Trends, best-effort) ──────────────────

def get_google_trends(competitor_name, timeout=15):
    """Get Google Trends interest for a competitor keyword. Best-effort."""
    try:
        from pytrends.request import TrendReq
        pytrends = TrendReq(hl='en-US', tz=360, timeout=timeout)
        kw = competitor_name.lower()
        pytrends.build_payload([kw], timeframe='today 3-m', geo='US')
        interest = pytrends.interest_over_time()
        if not interest.empty:
            vals = interest[kw].tolist()
            return {
                "keyword": kw,
                "avg_3m": round(sum(vals) / max(len(vals), 1), 1),
                "max_3m": max(vals) if vals else 0,
                "trend": "up" if len(vals) >= 2 and vals[-1] > vals[0] else ("down" if vals else "flat"),
                "data_points": len(vals),
            }
    except ImportError:
        pass
    except Exception:
        pass
    return None


# ── Instagram/TikTok (Scrapling, best-effort) ──────────────

def get_social_activity(competitor_name, social_cfg):
    """Check Instagram/TikTok for competitor activity."""
    results = {}
    try:
        from scrapling_fetcher import ScraplingFetcher
        fetcher = ScraplingFetcher()
        if social_cfg.get("instagram"):
            url = f"https://www.instagram.com/{social_cfg['instagram'].strip('@')}/"
            try:
                r = fetcher.fetch(url, stealth=True)
                results["instagram"] = {"url": url, "success": r.get("success", False)}
            except Exception:
                results["instagram"] = {"url": url, "success": False, "error": "scrapling failed"}
        if social_cfg.get("tiktok"):
            url = f"https://www.tiktok.com/@{social_cfg['tiktok'].strip('@')}"
            try:
                r = fetcher.fetch(url, stealth=True)
                results["tiktok"] = {"url": url, "success": r.get("success", False)}
            except Exception:
                results["tiktok"] = {"url": url, "success": False, "error": "scrapling failed"}
    except ImportError:
        results["_note"] = "Scrapling not installed"
    except Exception as e:
        results["_error"] = str(e)[:200]
    return results


# ── Main collection ────────────────────────────────────────

def collect(base_dir):
    """
    Main entry point.
    Iterates competitor websites, scrapes target pages, returns structured results.
    """
    load_env(base_dir)
    run_id = make_run_id()
    print(f"[Website Monitor] Run ID: {run_id}")
    print(f"[Website Monitor] Monitoring {len(WEBSITE_PAGES)} competitor websites")

    all_results = []
    competitor_config_path = base_dir / "data" / "competitors.json"
    competitor_config = {}
    if competitor_config_path.exists():
        with open(competitor_config_path) as f:
            competitor_config = json.load(f)

    for comp_key, pages in WEBSITE_PAGES.items():
        comp_info = competitor_config.get("competitors", {}).get(comp_key, {})
        brand_name = comp_info.get("brand_name", comp_key.capitalize())
        social_cfg = comp_info.get("social", {})
        print(f"\n  [{brand_name}] Scanning website...")

        site_result = {
            "run_id": run_id,
            "competitor": comp_key,
            "brand_name": brand_name,
            "captured_at": now_iso(),
            "homepage": pages.get("homepage", ""),
            "prices": [],
            "discounts": [],
            "news_count": 0,
            "news_summaries": [],
            "google_trends": None,
            "social_activity": {},
        }

        # 1. Product page prices
        for product_url in pages.get("product_pages", []):
            html, status = fetch_page(product_url)
            if status == 200 and html:
                prices = extract_prices(html)
                discounts = extract_discounts(html)
                site_result["prices"].extend(prices)
                site_result["discounts"].extend(discounts)
                print(f"    Product page: {product_url[:60]}... -> {len(prices)} prices, {len(discounts)} promos")
            else:
                print(f"    Product page failed: {product_url[:60]}... (status={status})")

        site_result["prices"] = list(set(site_result["prices"]))[:10]
        site_result["discounts"] = list(set(site_result["discounts"]))[:8]

        # 2. News/Blog
        for news_key in ["news_url", "blog_url"]:
            news_url = pages.get(news_key, "")
            if not news_url:
                continue
            html, status = fetch_page(news_url)
            if status == 200 and html:
                count = count_articles(html)
                summaries = extract_article_summaries(html)
                site_result["news_count"] += count
                site_result["news_summaries"].extend(summaries)
                print(f"    {news_key}: {count} articles, {len(summaries)} summaries")
            else:
                print(f"    {news_key} failed: {news_url[:60]}... (status={status})")
            time.sleep(1)

        site_result["news_summaries"] = site_result["news_summaries"][:5]

        # 3. Google Trends
        print(f"    Google Trends...")
        trends = get_google_trends(brand_name)
        if trends:
            site_result["google_trends"] = trends
            print(f"    -> avg={trends['avg_3m']}, trend={trends['trend']}")
        else:
            print(f"    -> pytrends unavailable")

        # 4. Social activity (best-effort)
        if social_cfg.get("instagram") or social_cfg.get("tiktok"):
            print(f"    Social activity (IG/TT)...")
            site_result["social_activity"] = get_social_activity(comp_key, social_cfg)
        else:
            site_result["social_activity"] = {"_note": "no social links configured"}

        all_results.append(site_result)
        time.sleep(2)

    # Save raw results
    raw_dir = base_dir / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_path = raw_dir / f"{run_id}_competitor_website.jsonl"
    save_jsonl(all_results, out_path)
    print(f"\n[Website Monitor] Saved {len(all_results)} competitor results to {out_path}")

    return all_results


if __name__ == "__main__":
    base_dir = setup_base_dir()
    collect(base_dir)

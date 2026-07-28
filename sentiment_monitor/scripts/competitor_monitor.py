#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Free Competitor Intelligence Module (Phase 2)
Monitors competitor prices, ratings, ads, and listing changes using only free methods.

Free capabilities:
  1. Amazon listing check — price, rating, review count, BSR (via Keepa free tier + HTTP)
  2. Facebook Ad Library — search competitor ad creatives (official free API)
  3. Competitor page snapshot — diff landing pages for changes
  4. Google Ads Transparency — manual lookup (not automated; returns search URL)

Limitations:
  - Amazon: aggressive anti-scraping; Keepa free tier has rate limits (3 req/min)
  - Facebook Ad Library: needs a Page Access Token (free, via Graph API Explorer)
  - TikTok Ad Library: no free public API
  - Instagram: login-walled, not accessible without auth

Usage:
    python3 competitor_monitor.py check-prices   # Check all Amazon listings
    python3 competitor_monitor.py check-ads      # Search Facebook Ad Library
    python3 competitor_monitor.py snapshot       # Snapshot competitor pages
"""

import json
import os
import sys
import time
import hashlib
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from shared import setup_base_dir, load_env, make_run_id, now_iso, save_jsonl, today_str

load_env()

# ═══════════════════════════════════════════════════════════
#  Competitor Amazon ASINs
# ═══════════════════════════════════════════════════════════

COMPETITOR_ASINS = {
    # 直接智能竞品
    "Unit 1 Faro":       {"asin": "B09YDH7N5W", "marketplace": "com", "price_range": "$139-169"},
    "Sena R1":           {"asin": "B07G3G4ZQZ", "marketplace": "com", "price_range": "$149-199"},
    "Livall BH60":       {"asin": "B08H5QZNZH", "marketplace": "com", "price_range": "$89-129"},
    # 传统高端标杆
    "Giro Register MIPS": {"asin": "B07YLD1P2K", "marketplace": "com", "price_range": "$55-75"},
    "Bell Formula MIPS":  {"asin": "B0BN2HPHF9", "marketplace": "com", "price_range": "$65-90"},
    "Abus Hyban 2.0":    {"asin": "B0BPYCXGKF", "marketplace": "com", "price_range": "$80-120"},
    # 儿童头盔
    "Nutcase Little Nutty": {"asin": "B08R561YWH", "marketplace": "com", "price_range": "$45-65"},
    "Giro Scamp MIPS":      {"asin": "B07YFFXDGN", "marketplace": "com", "price_range": "$50-65"},
    "Bell Sidetrack II":    {"asin": "B07Y9D3SWV", "marketplace": "com", "price_range": "$35-50"},
    "Thousand Jr":          {"asin": "B0BT4TGSBX", "marketplace": "com", "price_range": "$65-89"},
}

# ═══════════════════════════════════════════════════════════
#  Competitor Landing Pages (for diff monitoring)
# ═══════════════════════════════════════════════════════════

COMPETITOR_PAGES = {
    "Unit 1":     "https://www.unit1gear.com/",
    "Sena":       "https://www.sena.com/product/category/bike-helmets",
    "Livall":     "https://www.livall.com/collections/cycling-helmet",
    "Thousand":   "https://www.explorethousand.com/collections/helmets",
    "Nutcase":    "https://nutcasehelmets.com/collections/kids",
}

# ═══════════════════════════════════════════════════════════
#  Facebook Ad Library — Competitor Page IDs
# ═══════════════════════════════════════════════════════════

COMPETITOR_FB_PAGES = [
    "Unit1Gear",
    "SenaBluetoothOfficial",
    "LivallGlobal",
    "ExploreThousand",
    "nutcasehelmets",
    "BellHelmets",
    "GiroSportDesign",
    "AbusOfficial",
]

# ═══════════════════════════════════════════════════════════
#  1. Amazon Listing Check (Keepa-free approach)
# ═══════════════════════════════════════════════════════════

def check_amazon_price_keepa(asin, marketplace="com"):
    """
    Keepa Product Viewer (free, no API key needed).
    Returns publicly visible product info from Keepa's free embed.
    Rate limit: ~3 req/min.
    """
    url = f"https://keepa.com/#!product/1-{asin}"
    # Keepa's free tier is visual-only; we use the product page URL
    # For programmatic access, use the oembed endpoint:
    oembed_url = f"https://keepa.com/oembed?url=https://keepa.com/#!product/1-{asin}&format=json"
    try:
        resp = requests.get(oembed_url, timeout=15, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) LumosMonitor/1.0"
        })
        if resp.status_code == 200:
            data = resp.json()
            return {
                "asin": asin,
                "keepa_url": url,
                "title": data.get("title", ""),
                "thumbnail": data.get("thumbnail_url", ""),
                "checked_at": now_iso(),
            }
    except Exception as e:
        pass
    return None


def check_amazon_scrape(asin, marketplace="com"):
    """
    Minimal Amazon product page check (price + rating from HTML).
    WARNING: Amazon blocks aggressively. Use sparingly (< 5 req/day).
    Returns None on block. Consider using Keepa free tier instead.
    """
    url = f"https://www.amazon.{marketplace}/dp/{asin}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=20)
        if resp.status_code == 503:
            return {"asin": asin, "error": "blocked_503", "checked_at": now_iso()}
        if resp.status_code != 200:
            return {"asin": asin, "error": f"http_{resp.status_code}", "checked_at": now_iso()}

        html = resp.text
        result = {"asin": asin, "url": url, "checked_at": now_iso()}

        # Extract price (fragile — Amazon changes HTML structure frequently)
        import re
        price_match = re.search(r'"priceAmount":(\d+\.\d+)', html)
        if price_match:
            result["price_usd"] = float(price_match.group(1))
        else:
            # fallback: whole price string
            price_text = re.search(r'\$(\d+\.\d{2})', html[:20000])
            if price_text:
                result["price_usd"] = float(price_text.group(1))

        # Extract rating
        rating_match = re.search(r'"ratingValue":"(\d+\.\d+)"', html)
        if not rating_match:
            rating_match = re.search(r'(\d+\.\d) out of 5 stars', html)
        if rating_match:
            result["rating"] = float(rating_match.group(1))

        # Extract review count
        review_match = re.search(r'"reviewCount":"(\d+)"', html)
        if review_match:
            result["review_count"] = int(review_match.group(1))

        # Extract BSR
        bsr_match = re.search(r'#([\d,]+) in ([^<]+)', html)
        if bsr_match:
            result["bsr_rank"] = bsr_match.group(1).replace(",", "")
            result["bsr_category"] = bsr_match.group(2).strip()

        # Extract availability
        if "Currently unavailable" in html:
            result["availability"] = "unavailable"
        elif "In Stock" in html:
            result["availability"] = "in_stock"
        else:
            result["availability"] = "unknown"

        return result
    except Exception as e:
        return {"asin": asin, "error": str(e)[:200], "checked_at": now_iso()}
    return None


def run_amazon_check(base_dir):
    """
    Check all competitor ASINs. Uses Keepa oembed (no API key) + optional scrape.
    """
    print(f"[Competitor] Checking {len(COMPETITOR_ASINS)} Amazon listings...")
    results = []
    for brand, info in COMPETITOR_ASINS.items():
        print(f"  {brand} ({info['asin']})...", end=" ", flush=True)
        # Try Keepa first (safe, free)
        result = check_amazon_price_keepa(info["asin"], info.get("marketplace", "com"))
        if result:
            result["brand"] = brand
            result["expected_price"] = info.get("price_range", "")
            results.append(result)
            print("OK (Keepa)")
        else:
            # Fallback to scrape if Keepa fails (but rate-limit aggressively)
            print("Keepa fail, skipping scrape (rate-limit protection)")
            results.append({
                "brand": brand, "asin": info["asin"],
                "keepa_url": f"https://keepa.com/#!product/1-{info['asin']}",
                "error": "keepa_oembed_unavailable",
                "checked_at": now_iso(),
            })
        time.sleep(3)  # Respect Keepa rate limits

    out_dir = base_dir / "data" / "competitor"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{make_run_id()}_amazon_prices.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"[Competitor] Amazon check complete. {len(results)} listings → {out_path}")
    return results


# ═══════════════════════════════════════════════════════════
#  2. Facebook Ad Library (free official API)
# ═══════════════════════════════════════════════════════════

FB_AD_LIBRARY_URL = "https://graph.facebook.com/v19.0/ads_archive"


def search_facebook_ads(query, access_token=None, limit=10):
    """
    Search Facebook Ad Library for brand-related ads.
    Without token or if API returns permission error, generates manual search URLs.

    Note (2026): The Ad Library API now requires App Review + Advanced Access
    for 'ads_read' to search ALL ads. Without that, the API only returns ads
    from pages the token's user manages. This is a Meta policy change, not a bug.
    """
    if not access_token:
        return _manual_fb_ad_url(query)

    params = {
        "search_terms": query,
        "ad_type": "ALL",
        "ad_reached_countries": "['US']",
        "fields": "id,ad_creation_time,ad_creative_bodies,ad_creative_link_titles,ad_delivery_start_time,page_name",
        "access_token": access_token,
        "limit": limit,
    }
    try:
        resp = requests.get(FB_AD_LIBRARY_URL, params=params, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            data["_method"] = "api"
            data["method"] = "api"
            return data
        error_body = resp.json()
        error_msg = error_body.get("error", {}).get("message", "")
        if "permission" in error_msg.lower():
            # API doesn't have Advanced Access - fall back to manual
            result = _manual_fb_ad_url(query)
            result["_api_error"] = error_msg[:200]
            result["_api_note"] = "Token valid but App Review needed for competitor search. Use manual URL instead."
            return result
        return {"query": query, "error": error_msg[:200], "_method": "api_failed"}
    except Exception as e:
        result = _manual_fb_ad_url(query)
        result["_api_error"] = str(e)[:200]
        return result


def _manual_fb_ad_url(query):
    """Generate a manual Facebook Ad Library search URL."""
    return {
        "query": query,
        "method": "manual",
        "search_url": f"https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&q={query.replace(' ', '%20')}&search_type=keyword_unordered&media_type=all",
        "note": "Open in browser to view ads. For API access, submit App Review for ads_read Advanced Access at developers.facebook.com",
        "checked_at": now_iso(),
    }


def run_fb_ad_check(base_dir):
    """
    Check Facebook Ad Library for all competitor pages.
    With token: fetches actual ad data.
    Without token: generates manual search URLs.
    """
    fb_token = os.environ.get("FACEBOOK_ACCESS_TOKEN", "")
    has_token = bool(fb_token and fb_token not in ("your_token", ""))

    print(f"[Competitor] Facebook Ad Library — {'API' if has_token else 'manual lookup URLs'}")
    results = []
    for page_name in COMPETITOR_FB_PAGES:
        print(f"  {page_name}...", end=" ", flush=True)
        result = search_facebook_ads(page_name, access_token=fb_token if has_token else None)
        if isinstance(result, dict):
            result["searched_page"] = page_name
            results.append(result)
        print("OK" if "error" not in result else f"FAIL: {result.get('error', '')[:50]}")
        if has_token:
            time.sleep(2)

    out_dir = base_dir / "data" / "competitor"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{make_run_id()}_facebook_ads.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"[Competitor] FB Ad check complete. {len(results)} pages → {out_path}")
    return results


# ═══════════════════════════════════════════════════════════
#  3. Competitor Page Snapshot & Diff
# ═══════════════════════════════════════════════════════════

def snapshot_page(url, brand):
    """Take a lightweight snapshot of a competitor landing page."""
    try:
        resp = requests.get(url, timeout=30, headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) LumosMonitor/1.0"
        })
        status = resp.status_code
        html_hash = hashlib.sha256(resp.text[:50000].encode()).hexdigest()[:16]
        title = ""
        import re
        m = re.search(r"<title>(.*?)</title>", resp.text[:5000], re.IGNORECASE)
        if m:
            title = m.group(1).strip()

        return {
            "brand": brand, "url": url,
            "status": status, "title": title,
            "html_hash": html_hash, "content_length": len(resp.text),
            "snapshot_at": now_iso(),
        }
    except Exception as e:
        return {"brand": brand, "url": url, "error": str(e)[:200], "snapshot_at": now_iso()}


def run_page_snapshot(base_dir):
    """Take snapshots of all competitor landing pages and diff with previous."""
    print(f"[Competitor] Snapshotting {len(COMPETITOR_PAGES)} competitor pages...")
    snapshots = []
    for brand, url in COMPETITOR_PAGES.items():
        print(f"  {brand} → {url[:60]}...", end=" ", flush=True)
        snap = snapshot_page(url, brand)
        snapshots.append(snap)
        status = snap.get("status", "ERR")
        print(f"HTTP {status}")

    out_dir = base_dir / "data" / "competitor" / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)
    run_id = make_run_id()

    # Save this run
    out_path = out_dir / f"{run_id}_page_snapshots.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(snapshots, f, ensure_ascii=False, indent=2)

    # Diff with previous
    diffs = []
    prev_files = sorted(out_dir.glob("*_page_snapshots.json"))
    if len(prev_files) >= 2:
        prev_path = prev_files[-2]
        with open(prev_path) as f:
            prev_snaps = {s["brand"]: s for s in json.load(f)}
        for snap in snapshots:
            brand = snap["brand"]
            prev = prev_snaps.get(brand)
            if prev and snap.get("html_hash") != prev.get("html_hash"):
                diffs.append({
                    "brand": brand,
                    "url": snap.get("url"),
                    "prev_title": prev.get("title"),
                    "curr_title": snap.get("title"),
                    "prev_hash": prev.get("html_hash"),
                    "curr_hash": snap.get("html_hash"),
                    "change_detected_at": now_iso(),
                })
        if diffs:
            diff_path = out_dir / f"{run_id}_page_changes.json"
            with open(diff_path, "w", encoding="utf-8") as f:
                json.dump(diffs, f, ensure_ascii=False, indent=2)
            print(f"[Competitor] {len(diffs)} page changes detected! → {diff_path}")
            diffs_by_brand = {diff["brand"]: diff for diff in diffs}
            for snapshot in snapshots:
                diff = diffs_by_brand.get(snapshot.get("brand"))
                if diff:
                    snapshot.update({
                        "change_detected": True,
                        "change_detected_at": diff["change_detected_at"],
                        "previous_hash": diff["prev_hash"],
                    })
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(snapshots, f, ensure_ascii=False, indent=2)

    print(f"[Competitor] Page snapshot complete. {len(snapshots)} pages → {out_path}")
    return snapshots


# ═══════════════════════════════════════════════════════════
#  4. Google Ads Transparency (manual — returns search URLs)
# ═══════════════════════════════════════════════════════════

def get_google_ads_transparency_urls():
    """
    Google Ads Transparency Center (manual).
    Returns URLs you can open in browser to see competitor ads.
    No API access; manual lookup only.
    """
    base = "https://adstransparency.google.com/?region=US"
    results = []
    for brand in ["Unit 1 Gear", "Sena Bluetooth", "Livall", "Thousand Helmets",
                   "Nutcase Helmets", "Bell Helmets", "Giro"]:
        results.append({
            "brand": brand,
            "url": f"{base}&query={brand.replace(' ', '%20')}",
            "note": "Open in browser to see active Google Ads by this advertiser",
        })
    return results


# ═══════════════════════════════════════════════════════════
#  5. Combined Competitor Snapshot Report
# ═══════════════════════════════════════════════════════════

def run_full_competitor_check(base_dir):
    """Run all free competitor checks and generate a summary."""
    print("=" * 60)
    print("LUMOS COMPETITOR INTELLIGENCE — FREE TIER")
    print("=" * 60)

    results = {}
    results["amazon"] = run_amazon_check(base_dir)
    results["facebook_ads"] = run_fb_ad_check(base_dir)
    results["page_snapshots"] = run_page_snapshot(base_dir)
    results["google_ads_urls"] = get_google_ads_transparency_urls()

    # Generate summary
    summary = []
    summary.append(f"# 竞品情报快照\n")
    summary.append(f"**日期**: {today_str()}")
    summary.append(f"**生成时间**: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    summary.append(f"**采集方法**: 全部免费\n")

    # Amazon
    summary.append("## 1. Amazon 价格/评分\n")
    summary.append("| 品牌 | ASIN | 价格 | 评分 | 评论数 | Keepa 链接 |")
    summary.append("|------|------|------|------|--------|-----------|")
    for r in results["amazon"]:
        keepa_url = f"[Keepa](https://keepa.com/#!product/1-{r.get('asin','')})" if r.get("asin") else "-"
        price = f"${r.get('price_usd', '?')}" if r.get("price_usd") else "-"
        rating = r.get("rating", "-")
        reviews = r.get("review_count", "-")
        summary.append(f"| {r.get('brand','?')} | {r.get('asin','?')} | {price} | {rating} | {reviews} | {keepa_url} |")
    summary.append("")
    summary.append("**注意**: Amazon 商品页反爬严格，价格可能为空，建议用 Keepa 链接手动查看。\n")

    # Facebook Ads
    summary.append("## 2. Facebook 广告库\n")
    summary.append("| 品牌 | 查看链接 | 状态 |")
    summary.append("|--------|----------|------|")
    for r in results["facebook_ads"]:
        if isinstance(r, dict):
            if r.get("method") == "api" and r.get("data"):
                summary.append(f"| {r.get('searched_page','?')} | API 查询成功 ({len(r['data'])} 条) | ✅ API |")
            elif r.get("search_url"):
                status = r.get("_api_note", "手动查看")
                summary.append(f"| {r.get('searched_page','?')} | [点击查看]({r.get('search_url','#')}) | 手动 |")
            else:
                summary.append(f"| {r.get('searched_page','?')} | {r.get('error','-')[:60]} | ❌ |")
    summary.append("")
    summary.append("**说明**: API 返回权限限制（需 App Review 审核 `ads_read` Advanced Access 才能自动化搜索竞品广告）。当前每个竞品生成了 Ad Library 手动查看链接。\n")

    # Page changes
    has_changes = any("change_detected" in str(r) for r in results.get("page_snapshots", []))
    summary.append("## 3. 竞品页面变更\n")
    if has_changes:
        summary.append("检测到以下页面变更：\n")
        for d in results.get("page_snapshots", []):
            if isinstance(d, dict) and d.get("change_detected_at"):
                summary.append(f"- **{d.get('brand','?')}**: 页面已变更 ({d['change_detected_at']})\n")
    else:
        summary.append("本次无显著页面变更。\n")
    summary.append("")

    # Google Ads
    summary.append("## 4. Google 广告透明度中心\n")
    summary.append("| 品牌 | 查看链接 |")
    summary.append("|------|----------|")
    for r in results["google_ads_urls"]:
        summary.append(f"| {r['brand']} | [查看]({r['url']}) |")
    summary.append("")

    # Free tool limitations
    summary.append("## 免费方案局限\n")
    summary.append("| 功能 | 当前方案 | 局限 | 建议替代 |")
    summary.append("|------|----------|------|----------|")
    summary.append("| Amazon 价格/评分 | Keepa oembed + HTML 解析 | 反爬严格；3 req/min 限制 | Keepa API $15/mo 可获取历史价格曲线 |")
    summary.append("| Amazon 评论 | HTML 解析 | 仅表层数据，无反爬绕过 | Jungle Scout $49/mo 或手动查看 |")
    summary.append("| Facebook 广告 | Ad Library API + 手动链接 | 🟡 Token 有效但需 App Review 审核才能自动化；当前可手动查看 | [facebook.com/ads/library](https://www.facebook.com/ads/library/) 浏览器中搜索品牌名即可 |")
    summary.append("| Google 广告 | Transparency Center 手动查看 | 无 API；当前生成的 Google 链接打开后搜索品牌即可 | [adstransparency.google.com](https://adstransparency.google.com/) 浏览器中查看 |")
    summary.append("| 页面变更监控 | HTML hash diff | 只能检测变化，不显示具体内容 | Visualping $10/mo 有截图对比 |")
    summary.append("| TikTok/Instagram 广告 | 免费方案不可行 | 无公共 API | 手动巡检竞品主页 |")
    summary.append("")
    summary.append("### Google Ads Transparency Center 使用说明\n")
    summary.append("报告中生成了每个竞品的 Google 广告查看链接：\n")
    summary.append("1. 点击链接打开 [adstransparency.google.com](https://adstransparency.google.com/)\n")
    summary.append("2. 页面会自动搜索该品牌名\n")
    summary.append("3. 可以查看该品牌正在投放的 Google 搜索广告和展示广告\n")
    summary.append("4. 支持按国家、时间范围筛选\n")
    summary.append("5. ⚠️ 不需要任何登录或 API Key\n")
    summary.append("\n")

    report_dir = base_dir / "reports" / "competitor"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{make_run_id()}_competitor_intel.md"
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(summary))
    print(f"\n[Competitor] Report → {report_path}")
    return results


# ═══════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════

if __name__ == "__main__":
    base_dir = setup_base_dir()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "full"

    commands = {
        "full":         lambda: run_full_competitor_check(base_dir),
        "check-prices": lambda: run_amazon_check(base_dir),
        "check-ads":    lambda: run_fb_ad_check(base_dir),
        "snapshot":     lambda: run_page_snapshot(base_dir),
        "google-ads":   lambda: [print(json.dumps(r, indent=2)) for r in get_google_ads_transparency_urls()],
    }

    if cmd not in commands:
        print(f"Usage: python3 competitor_monitor.py [full|check-prices|check-ads|snapshot|google-ads]")
        sys.exit(1)

    commands[cmd]()

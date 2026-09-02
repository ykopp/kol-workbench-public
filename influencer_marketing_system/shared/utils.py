"""Utility functions shared across all layers."""


import csv
import json
import os
import re
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, TextIO, Tuple
from urllib.parse import urljoin, urlparse

import yaml


# ---- YAML Config Loading ----

def load_yaml_config(path: Path) -> Dict[str, Any]:
    """Load a YAML config file."""
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


# ---- Text Normalization ----

def clean_text(value: Optional[str], limit: int = 500) -> str:
    """Clean and truncate text."""
    if not value:
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()[:limit]


# ---- Number Parsing ----

def parse_compact_number(value: str) -> Optional[int]:
    """Parse compact number formats like '1.2K', '3M', '5.5万'."""
    if not value:
        return None
    value = str(value).strip().replace(",", "").replace(" ", "")
    match = re.search(r"([\d.]+)\s*(万|千|K|k|M|m|B|b)?", value, flags=re.I)
    if not match:
        return None
    number = float(match.group(1))
    unit = (match.group(2) or "").lower()
    multiplier = {
        "万": 10_000,
        "千": 1_000,
        "k": 1_000,
        "m": 1_000_000,
        "b": 1_000_000_000,
    }.get(unit, 1)
    return int(number * multiplier)


def parse_subscriber_count(text: str) -> str:
    """Parse YouTube-style subscriber count text."""
    patterns = [
        r"([\d.,]+\s*(?:万|千)?位订阅者)",
        r"([\d.,]+\s*[KMB] subscribers)",
        r"([\d.,]+ subscribers)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return clean_text(match.group(1))
    return "Unknown"


def parse_video_count(text: str) -> str:
    """Parse video count from channel text."""
    patterns = [
        r"([\d,]+\s*个视频)",
        r"([\d,]+ videos)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return clean_text(match.group(1))
    return "Unknown"


# ---- URL Helpers ----

def is_youtube_url(url: str) -> bool:
    """Check if URL is a YouTube URL."""
    host = urlparse(url).netloc.lower()
    return "youtube.com" in host or "youtu.be" in host


def is_platform_url(url: str, platform_domains: Tuple[str, ...] = ("youtube.com", "instagram.com", "tiktok.com", "reddit.com")) -> bool:
    """Check if URL belongs to a known social media platform."""
    host = urlparse(url).netloc.lower()
    return any(domain in host for domain in platform_domains)


def normalize_url(url: str) -> str:
    """Normalize a URL by removing tracking params and standardizing format."""
    if not url:
        return ""
    url = url.strip()
    parsed = urlparse(url)
    if not parsed.scheme:
        return url
    # Keep only essential query params
    keep_q = {}
    from urllib.parse import parse_qs, urlencode, urlunparse
    query_params = parse_qs(parsed.query)
    if "youtube.com" in parsed.netloc and "v" in query_params:
        keep_q["v"] = query_params["v"][:1]
    return urlunparse((
        parsed.scheme,
        parsed.netloc,
        parsed.path,
        "",
        urlencode(keep_q, doseq=True),
        "",
    ))


def youtube_videos_url(profile_url: str) -> str:
    """Convert a YouTube channel URL to its /videos page."""
    if "/videos" in profile_url:
        return profile_url
    return profile_url.rstrip("/") + "/videos"


def extract_handle(url: str, platform: str) -> str:
    """Extract creator handle from a platform URL."""
    if not url:
        return ""
    if platform in ("youtube", "tiktok"):
        m = re.search(r"/@([A-Za-z0-9._-]+)", url)
        return m.group(1) if m else ""
    if platform == "instagram":
        m = re.search(r"instagram\.com/([A-Za-z0-9._-]+)/?", url)
        if m and m.group(1).lower() not in {
            "about",
            "accounts",
            "developer",
            "direct",
            "directory",
            "explore",
            "legal",
            "p",
            "privacy",
            "reel",
            "reels",
            "stories",
            "terms",
            "tv",
        }:
            return m.group(1)
    return ""


# ---- Content Classification ----

def classify_content_type(title: str) -> str:
    """Classify content type based on title keywords."""
    t = title.lower()
    if any(w in t for w in [" vs ", "versus", "compare", "comparison", "对比"]):
        return "Comparison"
    if any(w in t for w in ["review", "tested", "test", "评测", "测评"]):
        return "Review"
    if any(w in t for w in ["best", "buying guide", "guide", "roundup", "gear", "accessories", "must have"]):
        return "Gear roundup"
    if any(w in t for w in ["commute", "commuter", "ride", "cycling", "bike", "e-bike", "ebike"]):
        return "Commuter lifestyle"
    if any(w in t for w in ["setup", "tutorial", "how to", "demo"]):
        return "Tech demo"
    if "podcast" in t:
        return "Podcast"
    if any(w in t for w in ["unboxing", "unbox", "开箱"]):
        return "Unboxing"
    return "Other"


# ---- KOL Layer Classification (A/B/C) ----

def classify_kol_layer(brand: str, text: str, url: str) -> Dict[str, Any]:
    """Classify KOL content into A/B/C layers based on brand mention and collaboration signals."""
    COLLAB_KWS = (
        "sponsored", "paid partnership", "ambassador", "partnership",
        "collab", "in partnership with", "#ad", "#sponsored",
    )
    brand_lower = brand.lower()
    variants = [brand_lower]
    if brand_lower == "unit 1":
        variants.extend(["unit1", "unit 1"])
    if brand_lower == "lumos":
        variants.append("ridelumos")

    t = ((text or "") + " " + (url or "")).lower()
    mention = any(v in t for v in variants)
    collab = any(k in t for k in COLLAB_KWS)

    if collab and mention:
        return {
            "kol_layer": "A",
            "mention_type": "official_collab",
            "brand_mention_strength": "high",
            "relevance_score": 0.92,
            "core_claim_eligible": "yes",
            "observed_or_inferred": "Observed",
            "confidence": 0.90,
        }
    if mention:
        return {
            "kol_layer": "B",
            "mention_type": "direct_mention",
            "brand_mention_strength": "medium",
            "relevance_score": 0.80,
            "core_claim_eligible": "yes",
            "observed_or_inferred": "Observed",
            "confidence": 0.78,
        }
    return {
        "kol_layer": "C",
        "mention_type": "category_related",
        "brand_mention_strength": "low",
        "relevance_score": 0.56,
        "core_claim_eligible": "no",
        "observed_or_inferred": "Inferred",
        "confidence": 0.55,
    }


# ---- Rating Helpers ----

def get_follower_tier(followers: Optional[int]) -> str:
    """Determine creator tier based on follower count."""
    if followers is None:
        return "unknown"
    if followers < 10_000:
        return "nano"
    if followers < 50_000:
        return "micro"
    if followers < 200_000:
        return "mid"
    if followers < 1_000_000:
        return "macro"
    return "mega"


def get_follower_coefficient(followers: Optional[int]) -> float:
    """Get influence coefficient based on follower count."""
    coefficients = {"nano": 0.5, "micro": 0.7, "mid": 0.9, "macro": 1.1, "mega": 1.3}
    return coefficients.get(get_follower_tier(followers), 0.5)


# ---- Engagement Rate ----

def calc_engagement_rate(likes: Optional[int], views: Optional[int]) -> Optional[float]:
    """Calculate engagement rate as likes/views * 100."""
    if not likes or not views or views == 0:
        return None
    return round((likes / views) * 100, 2)


# ---- File I/O Helpers ----

@contextmanager
def _atomic_text_writer(path: Path) -> Iterator[TextIO]:
    """Write a text artifact atomically so readers never observe truncation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, path)
    finally:
        Path(temporary_name).unlink(missing_ok=True)

def read_tsv(path: Path) -> List[Dict[str, str]]:
    """Read a TSV file into a list of dicts."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def write_tsv(path: Path, rows: List[Dict[str, Any]], fieldnames: Optional[List[str]] = None) -> None:
    """Write a list of dicts to a TSV file."""
    if fieldnames is None and rows:
        fieldnames = list(rows[0].keys())
    with _atomic_text_writer(path) as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or [], delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_json(path: Path) -> Any:
    """Read a JSON file."""
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: Any) -> None:
    """Write data to a JSON file."""
    with _atomic_text_writer(path) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def read_jsonl(path: Path) -> List[Dict[str, Any]]:
    """Read a JSONL file."""
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    """Write a list of dicts to a JSONL file."""
    with _atomic_text_writer(path) as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

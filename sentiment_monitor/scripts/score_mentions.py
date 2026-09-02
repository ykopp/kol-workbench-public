#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Mention Scoring & Classification
SINGLE SOURCE OF TRUTH for topic, sentiment, severity classification.
All collector modules produce raw mentions; only this module classifies.
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from shared import setup_base_dir, load_env, load_jsonl, save_jsonl, make_run_id, compute_content_hash


# ── Classification: Topic ──────────────────────────────────

TOPIC_RULES = [
    # (topic, keywords, required_source_check)
    # Higher priority first. Returns first match.
    ("safety", [
        "crash", "accident", "injury", "died", "kill", "saved my life",
        "helmet failed", "broke while riding", "emergency", "hospital",
        "concussion", "impact", "protective", "saved me",
        "dangerous", "unsafe", "not safe", "hazard",
    ]),
    ("media", None),  # special: source-URL based, see classify_topic()
    ("service", [
        "warranty", "refund", "return", "customer service", "support",
        "no response", "RMA", "replacement", "exchange",
    ]),
    ("quality", [
        "battery", "charging", "broken", "defect", "failed", "waterproof",
        "rain", "stopped working", "faulty", "malfunction", "drain",
        "poor quality", "fell apart",
    ]),
    ("purchase_question", [
        "should i buy", "worth it", "recommend", "recommendation",
        "which one", "help me decide", "considering",
    ]),
    ("price", [
        "expensive", "price", "cost", "cheap", "discount", "overpriced", "worth the",
    ]),
    ("competitor", [
        "vs ", "versus", "compared to", "alternatives", "better than",
        "sena", "thousand", "abus", "woom", "woom ready",
    ]),
]

MEDIA_SOURCE_DOMAINS = [
    "bicycleretailer", "bikebiz", "cyclingindustry", "bike-eu",
    "bikeradar", "cyclingweekly", "road.cc", "gearjunkie",
    "electricbikereport", "outdoorgearlab", "electrek", "nbda",
    "thelatzreport", "producthunt", "dcrainmaker",
    "theverge", "engadget", "gizmodo", "wired", "techcrunch", "ebike-mtb",
]

LUMOS_IDENTIFIERS = ("lumos", "nyxel", "kickstart", "firefly", "snapix")
TRACKING_QUERY_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid"}


def normalize_source_url(source_url):
    """Return a stable URL identity without fragments or common tracking parameters."""
    raw_url = (source_url or "").strip()
    if not raw_url:
        return ""
    try:
        parsed = urlsplit(raw_url)
    except ValueError:
        return raw_url.rstrip("/").lower()

    if not parsed.netloc:
        return raw_url.rstrip("/").lower()

    try:
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return raw_url.rstrip("/").lower()
    netloc = hostname
    if port and not ((parsed.scheme == "http" and port == 80) or (parsed.scheme == "https" and port == 443)):
        netloc = f"{hostname}:{port}"

    path = parsed.path.rstrip("/") or "/"
    query = urlencode(sorted(
        (key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_QUERY_PARAMS
    ), doseq=True)
    return urlunsplit((parsed.scheme.lower() or "https", netloc, path, query, ""))


def _mention_text(mention):
    return " ".join([
        mention.get("title", "") or "",
        mention.get("content_excerpt", "") or "",
        mention.get("source_url", "") or "",
    ]).lower()


def is_lumos_relevant(mention):
    """Require direct brand or product evidence before assigning Lumos risk."""
    text = _mention_text(mention)
    return any(identifier in text for identifier in LUMOS_IDENTIFIERS)


def apply_brand_relevance(mention):
    """Downgrade broad-search results that do not contain Lumos evidence."""
    if is_lumos_relevant(mention):
        return True

    current_scope = mention.get("brand_scope", "unknown")
    if current_scope not in ("category", "competitor"):
        mention["brand_scope"] = "unknown"
    mention.setdefault("_semantic_quality_issues", []).append("insufficient Lumos relevance")
    return False


def classify_topic(mention):
    """Unified topic classification. Priority: safety > media > service > quality > purchase > price > competitor."""
    text = _mention_text(mention)
    source_url = (mention.get("source_url", "") or "").lower()

    if not is_lumos_relevant(mention):
        return "other"

    # Safety: highest priority
    safety_kws = [
        "crash", "accident", "injury", "died", "kill", "saved my life",
        "helmet failed", "broke while riding", "emergency", "hospital",
        "concussion", "impact", "protective", "saved me",
        "dangerous", "unsafe", "not safe", "hazard",
    ]
    if any(w in text for w in safety_kws):
        return "safety"

    # Media: source URL & content keywords
    if any(d in source_url for d in MEDIA_SOURCE_DOMAINS):
        return "media"
    if any(w in text for w in ["review", "unboxing", "hands-on", "first ride",
                                "tested", "rating", "verdict"]):
        return "media"

    # Remaining topics in priority order
    for topic, keywords in TOPIC_RULES:
        if topic in ("safety", "media"):
            continue
        if keywords and any(w in text for w in keywords):
            return topic

    return "other"


# ── Classification: Sentiment ──────────────────────────────

NEG_WORDS = [
    "bad", "terrible", "awful", "broken", "fail", "issue", "problem",
    "complaint", "disappointed", "return", "refund", "waste", "useless",
    "poor", "cheap", "defect", "dangerous", "overpriced", "worst", "avoid",
    "recall", "warning", "danger", "hazard", "flaw",
]

POS_WORDS = [
    "great", "amazing", "love", "awesome", "fantastic", "excellent",
    "best", "perfect", "saved", "recommend", "wonderful", "impressive",
    "superb", "brilliant", "game changer", "must-have", "worth it",
    "outstanding",
]


def classify_sentiment(mention):
    """Unified sentiment classification with basic local negation handling."""
    text = _mention_text(mention)
    has_neg = False
    has_pos = False
    for word in NEG_WORDS:
        for match in re.finditer(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text):
            prefix = text[max(0, match.start() - 20):match.start()]
            negated = bool(re.search(r"\b(?:not|no|never|without)\s+$", prefix))
            has_pos = has_pos or negated
            has_neg = has_neg or not negated
    for word in POS_WORDS:
        for match in re.finditer(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text):
            prefix = text[max(0, match.start() - 20):match.start()]
            negated = bool(re.search(r"\b(?:not|no|never|without)\s+$", prefix))
            has_neg = has_neg or negated
            has_pos = has_pos or not negated
    if has_neg and has_pos:
        return "mixed"
    if has_neg:
        return "negative"
    if has_pos:
        return "positive"
    return "neutral"


# ── Classification: Severity ───────────────────────────────

def classify_severity(mention):
    """
    Risk-based severity: topic + sentiment + safety signals.
    """
    topic = mention.get("topic", "other")
    sentiment = mention.get("sentiment", "neutral")
    text = _mention_text(mention)

    if not is_lumos_relevant(mention):
        return "low"

    # Safety always high
    if topic == "safety":
        safety_signals = ["crash", "accident", "injury", "died", "saved my life",
                          "helmet failed", "broke while riding"]
        if any(s in text for s in safety_signals):
            return "critical" if "died" in text or "hospital" in text else "high"
        return "high"

    # Quality + negative -> medium
    if topic == "quality" and sentiment in ("negative", "mixed"):
        return "medium"

    # Service + negative -> medium
    if topic == "service" and sentiment == "negative":
        return "medium"

    # Media + negative -> medium
    if topic == "media" and sentiment == "negative":
        return "high"  # bad reviews deserve attention

    return "low"


# ── Data Quality Validation ────────────────────────────────

def validate_mention(m):
    """
    Validate a mention's data fields and assign data_quality.
    Checks: social metrics sanity, URL presence, confidence consistency.
    Returns: "normal" | "anomaly" | "pending"
    """
    issues = list(dict.fromkeys(
        m.get("_semantic_quality_issues", []) + m.get("_validation_issues", [])
    ))

    # Social metrics sanity: score/comments should be >= 0
    score_val = m.get("score", 0)
    if isinstance(score_val, (int, float)) and score_val < 0:
        issues.append(f"negative score: {score_val}")

    num_comments = m.get("num_comments", 0)
    if isinstance(num_comments, (int, float)) and num_comments < 0:
        issues.append(f"negative num_comments: {num_comments}")

    # URL must be present for web/reddit/youtube sources
    source = m.get("source", "")
    source_url = m.get("source_url", "")
    if source in ("web", "reddit", "youtube") and not source_url:
        issues.append("missing source_url")

    if not m.get("published_at"):
        issues.append("missing published_at")

    # Confidence should be valid enum
    confidence = m.get("confidence", "medium")
    if confidence not in ("high", "medium", "low"):
        issues.append(f"invalid confidence: {confidence}")
        m["confidence"] = "low"

    # Content excerpt should not be empty for non-amazon sources
    if source != "amazon" and not m.get("content_excerpt", "").strip():
        issues.append("empty content_excerpt")

    if issues:
        m["_validation_issues"] = list(dict.fromkeys(issues))
        return "anomaly"

    return "normal"


# ── Scoring ────────────────────────────────────────────────

def score_mention(m):
    """Calculate weighted importance score for ranking."""
    base = 0

    # Base: engagement
    base += min(m.get("score", 0) / 100, 10)
    base += min(m.get("num_comments", 0) * 2, 10)

    # Severity
    severity_weight = {"critical": 40, "high": 20, "medium": 8, "low": 2}
    base += severity_weight.get(m.get("severity", "low"), 2)

    # Confidence
    confidence = m.get("confidence", "medium")
    if confidence == "high":
        base *= 1.5
    elif confidence == "low":
        base *= 0.5

    # Sentiment
    if m.get("sentiment") == "negative":
        base *= 1.3
    elif m.get("sentiment") == "positive":
        base *= 0.8

    # Topic weight
    topic_weight = {
        "safety": 3.0, "quality": 2.0, "service": 2.0,
        "media": 1.0, "price": 0.8, "purchase_question": 0.6,
        "competitor": 0.5, "other": 0.3,
    }
    base *= topic_weight.get(m.get("topic", "other"), 0.3)

    return round(base, 1)


# ── Dedup ──────────────────────────────────────────────────

def _identity_hash(mention):
    content_hash = (mention.get("content_hash") or "").strip()
    if content_hash:
        return content_hash
    text = " ".join([
        mention.get("title", "") or "",
        mention.get("content_excerpt", "") or "",
    ]).strip()
    return compute_content_hash(text) if text else ""


def _number(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _best_text(records, field):
    values = {str(record.get(field) or "") for record in records}
    return max(values, key=lambda value: (len(value), value)) if values else ""


def _evidence_rank(record):
    confidence_rank = {"high": 3, "medium": 2, "low": 1}.get(record.get("confidence"), 0)
    scope_rank = {"lumos": 4, "competitor": 3, "category": 2, "unknown": 1}.get(
        record.get("brand_scope"), 0
    )
    return (
        confidence_rank,
        scope_rank,
        bool(normalize_source_url(record.get("source_url", ""))),
        len(record.get("content_excerpt", "") or ""),
        len(record.get("title", "") or ""),
        _number(record.get("score")),
        _number(record.get("num_comments")),
        json.dumps(record, ensure_ascii=False, sort_keys=True, default=str),
    )


def _merged_list(records, plural_field, singular_field=None):
    values = set()
    for record in records:
        existing = record.get(plural_field, [])
        if isinstance(existing, list):
            values.update(str(value) for value in existing if value)
        if singular_field and record.get(singular_field):
            values.add(str(record[singular_field]))
    return sorted(values)


def _merge_mentions(records):
    """Merge a duplicate group deterministically while retaining strongest evidence."""
    strongest = max(records, key=_evidence_rank)
    merged = dict(strongest)
    merged["title"] = _best_text(records, "title")
    merged["content_excerpt"] = _best_text(records, "content_excerpt")
    merged["score"] = max((_number(record.get("score")) for record in records), default=0)
    merged["num_comments"] = max((_number(record.get("num_comments")) for record in records), default=0)

    confidence = max(
        (record.get("confidence", "") for record in records),
        key=lambda value: ({"high": 3, "medium": 2, "low": 1}.get(value, 0), value),
        default="medium",
    )
    scope = max(
        (record.get("brand_scope", "") for record in records),
        key=lambda value: ({"lumos": 4, "competitor": 3, "category": 2, "unknown": 1}.get(value, 0), value),
        default="unknown",
    )
    merged["confidence"] = confidence or "medium"
    merged["brand_scope"] = scope or "unknown"
    owners = sorted({
        str(record.get("action_owner")) for record in records
        if record.get("action_owner") not in (None, "", "none")
    })
    if owners:
        merged["action_owner"] = owners[0]
    status_rank = {"new": 0, "open": 1, "in_review": 2, "resolved": 3, "closed": 4}
    statuses = {str(record.get("action_status")) for record in records if record.get("action_status")}
    if statuses:
        merged["action_status"] = max(statuses, key=lambda value: (status_rank.get(value, 1), value))

    normalized_urls = sorted({
        normalize_source_url(record.get("source_url", "")) for record in records
        if normalize_source_url(record.get("source_url", ""))
    })
    if normalized_urls:
        merged["source_url"] = normalized_urls[0]
    merged["source_urls"] = _merged_list(records, "source_urls", "source_url")
    merged["sources"] = _merged_list(records, "sources", "source")
    merged["platforms"] = _merged_list(records, "platforms", "platform")
    merged["queries"] = _merged_list(records, "queries", "query")
    merged["run_ids"] = _merged_list(records, "run_ids", "run_id")

    seen_times = sorted({
        value for record in records for value in (
            record.get("first_seen_at"), record.get("captured_at"), record.get("last_seen_at"),
        ) if value
    })
    if seen_times:
        merged["first_seen_at"] = seen_times[0]
        merged["last_seen_at"] = seen_times[-1]

    hashes = sorted({(record.get("content_hash") or "").strip() for record in records if record.get("content_hash")})
    merged["content_hash"] = hashes[0] if hashes else _identity_hash(merged)
    return merged


def deduplicate(mentions):
    """Deduplicate by normalized URL or content hash, preserving provenance."""
    copied = [dict(m) for m in mentions]
    parent = list(range(len(copied)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left, right):
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    url_indexes = {}
    hash_indexes = {}
    for index, mention in enumerate(copied):
        canonical_url = normalize_source_url(mention.get("source_url", ""))
        content_hash = _identity_hash(mention)
        if canonical_url:
            if canonical_url in url_indexes:
                union(index, url_indexes[canonical_url])
            url_indexes[canonical_url] = index
        if content_hash:
            if content_hash in hash_indexes:
                union(index, hash_indexes[content_hash])
            hash_indexes[content_hash] = index

    groups = {}
    for index, mention in enumerate(copied):
        groups.setdefault(find(index), []).append(mention)
    merged = [_merge_mentions(records) for records in groups.values()]
    return sorted(merged, key=lambda mention: (
        mention.get("source_url", ""), mention.get("content_hash", ""), mention.get("source", "")
    ))


# ── Full Scoring Pipeline ─────────────────────────────────

def load_all_raw_mentions(base_dir, run_id=None):
    """Load raw mentions, optionally restricted to one collection run."""
    raw_dir = base_dir / "data" / "raw"
    all_mentions = []
    prefix = f"{run_id}_" if run_id else "*_"
    for suffix in ["reddit*.jsonl", "youtube*.jsonl", "web*.jsonl"]:
        pattern = f"{prefix}{suffix}"
        for f in sorted(raw_dir.glob(pattern)):
            all_mentions.extend(load_jsonl(f))
    return all_mentions


def parse_published_at(value):
    """Parse collector timestamps into UTC-aware values for window filtering."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def filter_mentions_by_window(mentions, days=None, now=None):
    """Return only published mentions in the requested window plus exclusion counts."""
    quality_warnings = {"missing_published_at": 0, "invalid_published_at": 0, "outside_window": 0}
    if days is None:
        return list(mentions), quality_warnings
    now = now or datetime.now(timezone.utc)
    now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    window_start = now - timedelta(days=days)
    in_window = []
    for mention in mentions:
        published_at = parse_published_at(mention.get("published_at"))
        if not mention.get("published_at"):
            quality_warnings["missing_published_at"] += 1
        elif published_at is None:
            quality_warnings["invalid_published_at"] += 1
        elif window_start <= published_at < now:
            in_window.append(mention)
        else:
            quality_warnings["outside_window"] += 1
    return in_window, quality_warnings


def score_and_save(base_dir, days=None, now=None, run_id=None):
    """Load, dedup, classify, score, save processed mentions."""
    load_env(base_dir)
    requested_run_id = run_id
    run_id = run_id or make_run_id()

    all_mentions = load_all_raw_mentions(base_dir, run_id=requested_run_id)
    windowed_mentions, window_quality = filter_mentions_by_window(all_mentions, days=days, now=now)
    print(f"[Scoring] Loaded {len(all_mentions)} raw mentions; {len(windowed_mentions)} in window")

    deduped = deduplicate(windowed_mentions)
    print(f"[Scoring] After dedup: {len(deduped)} mentions")

    for m in deduped:
        apply_brand_relevance(m)
        m["topic"] = classify_topic(m)
        m["sentiment"] = classify_sentiment(m)
        m["severity"] = classify_severity(m)
        m["data_quality"] = validate_mention(m)
        m["score"] = score_mention(m)

    deduped.sort(key=lambda x: x.get("score", 0), reverse=True)

    processed_dir = base_dir / "data" / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)

    # CSV
    csv_path = processed_dir / f"{run_id}_mentions_scored.csv"
    fieldnames = [
        "run_id", "source", "platform", "query", "source_url", "source_urls", "sources", "queries", "first_seen_at", "last_seen_at", "title",
        "author_name", "author_id", "author_handle", "author_profile_url",
        "content_excerpt", "published_at", "captured_at",
        "brand_scope", "product", "topic", "sentiment",
        "severity", "confidence", "data_quality", "score", "num_comments",
        "action_owner", "action_status",
    ]
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for m in deduped:
            writer.writerow(m)

    # JSONL
    jsonl_path = processed_dir / f"{run_id}_mentions_scored.jsonl"
    save_jsonl(deduped, jsonl_path)

    # Stats
    total = len(deduped)
    by_source = Counter(m.get("source", "unknown") for m in deduped)
    by_sentiment = Counter(m.get("sentiment", "neutral") for m in deduped)
    by_topic = Counter(m.get("topic", "other") for m in deduped)
    by_severity = Counter(m.get("severity", "low") for m in deduped)
    by_product = Counter(m.get("product", "unknown") for m in deduped)

    by_quality = Counter(m.get("data_quality", "normal") for m in deduped)

    print(f"[Scoring] Saved: {csv_path}")
    print(f"[Scoring] Stats: {total} mentions")
    print(f"  By source: {dict(by_source)}")
    print(f"  By sentiment: {dict(by_sentiment)}")
    print(f"  By topic: {dict(by_topic)}")
    print(f"  By severity: {dict(by_severity)}")
    print(f"  By product: {dict(by_product)}")
    print(f"  By data_quality: {dict(by_quality)}")

    return {
        "total": total,
        "raw_count": len(windowed_mentions),
        "window_days": days,
        "window_quality": window_quality,
        "by_source": dict(by_source),
        "by_sentiment": dict(by_sentiment),
        "by_topic": dict(by_topic),
        "by_severity": dict(by_severity),
        "by_product": dict(by_product),
        "by_data_quality": dict(by_quality),
        "mentions": deduped,
        "run_id": run_id,
    }


if __name__ == "__main__":
    base_dir = setup_base_dir()
    result = score_and_save(base_dir)
    print(f"[Scoring] Done. Processed {result['total']} mentions.")

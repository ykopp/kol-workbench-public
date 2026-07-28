#!/usr/bin/env python3
"""SQLite persistence for scored Lumos mentions."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from shared import setup_base_dir
from score_mentions import normalize_source_url

DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS mentions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    content_hash TEXT UNIQUE NOT NULL,
    source TEXT,
    platform TEXT,
    source_url TEXT,
    title TEXT,
    content_excerpt TEXT,
    published_at TEXT,
    captured_at TEXT,
    brand_scope TEXT,
    product TEXT,
    topic TEXT,
    sentiment TEXT,
    severity TEXT,
    confidence TEXT,
    data_quality TEXT DEFAULT 'normal',
    score REAL,
    num_comments INTEGER,
    action_owner TEXT DEFAULT 'none',
    action_status TEXT DEFAULT 'new',
    first_seen_at TEXT,
    last_seen_at TEXT,
    sources_json TEXT DEFAULT '[]',
    source_urls_json TEXT DEFAULT '[]',
    queries_json TEXT DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_mentions_run_id ON mentions(run_id);
CREATE INDEX IF NOT EXISTS idx_mentions_topic ON mentions(topic);
CREATE INDEX IF NOT EXISTS idx_mentions_sentiment ON mentions(sentiment);
CREATE INDEX IF NOT EXISTS idx_mentions_severity ON mentions(severity);
CREATE INDEX IF NOT EXISTS idx_mentions_source ON mentions(source);
CREATE INDEX IF NOT EXISTS idx_mentions_source_url ON mentions(source_url);
CREATE INDEX IF NOT EXISTS idx_mentions_captured_at ON mentions(captured_at);

CREATE TABLE IF NOT EXISTS run_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT UNIQUE NOT NULL,
    pipeline_mode TEXT,
    started_at TEXT,
    completed_at TEXT,
    total_raw INTEGER,
    total_deduped INTEGER,
    sources_json TEXT,
    sentiment_json TEXT,
    topic_json TEXT,
    severity_json TEXT,
    status TEXT DEFAULT 'completed'
);

CREATE TABLE IF NOT EXISTS trend_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_date TEXT NOT NULL,
    total_mentions INTEGER,
    positive_pct REAL,
    neutral_pct REAL,
    negative_pct REAL,
    mixed_pct REAL,
    critical_count INTEGER,
    high_count INTEGER,
    medium_count INTEGER,
    top_topics_json TEXT,
    top_products_json TEXT,
    created_at TEXT
);
"""

MIGRATION_COLUMNS = {
    "sources_json": "TEXT DEFAULT '[]'",
    "source_urls_json": "TEXT DEFAULT '[]'",
    "queries_json": "TEXT DEFAULT '[]'",
    "mixed_pct": "REAL",
}


def _base_dir(base_dir):
    """Resolve legacy calls while keeping all DB operations tied to one root."""
    return Path(base_dir).resolve() if base_dir is not None else setup_base_dir()


def get_db_path(base_dir=None):
    db_dir = _base_dir(base_dir) / "data"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "monitor.db"


def get_connection(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db(base_dir=None):
    """Initialize the schema in the caller's data root."""
    db_path = get_db_path(base_dir)
    conn = get_connection(db_path)
    try:
        conn.executescript(DB_SCHEMA)
        mention_columns = {row["name"] for row in conn.execute("PRAGMA table_info(mentions)")}
        trend_columns = {row["name"] for row in conn.execute("PRAGMA table_info(trend_snapshots)")}
        for column, definition in MIGRATION_COLUMNS.items():
            table = "trend_snapshots" if column == "mixed_pct" else "mentions"
            existing_columns = trend_columns if table == "trend_snapshots" else mention_columns
            if column not in existing_columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        conn.commit()
    finally:
        conn.close()
    print(f"[DB] Initialized at {db_path}")
    return db_path


def _json_list(value):
    if not value:
        return []
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _merged_values(existing, incoming):
    values = []
    for value in existing + incoming:
        if value and value not in values:
            values.append(value)
    return values


def _mention_provenance(mention):
    source_url = normalize_source_url(mention.get("source_url", ""))
    return {
        "sources": _merged_values(mention.get("sources", []), [mention.get("source", "")]),
        "source_urls": _merged_values(mention.get("source_urls", []), [source_url]),
        "queries": _merged_values(mention.get("queries", []), [mention.get("query", "")]),
        "source_url": source_url,
    }


def upsert_mentions(mentions, run_id, base_dir=None):
    """Upsert mentions in ``base_dir``, matching normalized URL or content hash."""
    db_path = init_db(base_dir)
    conn = get_connection(db_path)
    now = datetime.now(timezone.utc).isoformat()
    inserted = 0
    updated = 0
    try:
        for mention in mentions:
            content_hash = (mention.get("content_hash") or "").strip()
            if not content_hash:
                print("  [DB WARN] Skipped mention without content_hash")
                continue
            provenance = _mention_provenance(mention)
            match_params = [content_hash]
            match_clause = "content_hash = ?"
            if provenance["source_url"]:
                match_clause = "content_hash = ? OR source_url = ?"
                match_params.append(provenance["source_url"])
            existing = conn.execute(
                f"SELECT * FROM mentions WHERE {match_clause} ORDER BY id LIMIT 1", match_params
            ).fetchone()

            values = (
                run_id, content_hash, mention.get("source", "unknown"), mention.get("platform", ""),
                provenance["source_url"], mention.get("title", ""), mention.get("content_excerpt", ""),
                mention.get("published_at", ""), mention.get("captured_at", ""),
                mention.get("brand_scope", "lumos"), mention.get("product", "unknown"),
                mention.get("topic", "other"), mention.get("sentiment", "neutral"),
                mention.get("severity", "low"), mention.get("confidence", "medium"),
                mention.get("data_quality", "normal"), mention.get("score", 0), mention.get("num_comments", 0),
                mention.get("action_owner", "none"), mention.get("action_status", "new"),
                mention.get("first_seen_at") or mention.get("captured_at") or now,
                mention.get("last_seen_at") or mention.get("captured_at") or now,
                json.dumps(provenance["sources"]), json.dumps(provenance["source_urls"]),
                json.dumps(provenance["queries"]),
            )

            if existing is None:
                conn.execute("""
                    INSERT INTO mentions (
                        run_id, content_hash, source, platform, source_url, title, content_excerpt,
                        published_at, captured_at, brand_scope, product, topic, sentiment, severity,
                        confidence, data_quality, score, num_comments, action_owner, action_status,
                        first_seen_at, last_seen_at, sources_json, source_urls_json, queries_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, values)
                inserted += 1
                continue

            existing_sources = _json_list(existing["sources_json"])
            existing_urls = _json_list(existing["source_urls_json"])
            existing_queries = _json_list(existing["queries_json"])
            sources = _merged_values(existing_sources, provenance["sources"])
            source_urls = _merged_values(existing_urls, provenance["source_urls"])
            queries = _merged_values(existing_queries, provenance["queries"])
            first_seen = min(filter(None, [existing["first_seen_at"], values[20]]))
            last_seen = max(filter(None, [existing["last_seen_at"], values[21]]))
            incoming_owner = values[18]
            incoming_status = values[19]
            action_owner = (
                existing["action_owner"]
                if incoming_owner in (None, "", "none") and existing["action_owner"] not in (None, "", "none")
                else incoming_owner
            )
            action_status = (
                existing["action_status"]
                if incoming_status in (None, "", "new") and existing["action_status"] not in (None, "", "new")
                else incoming_status
            )
            # Preserve the stored hash when URL identity caused the match; it may be referenced externally.
            conn.execute("""
                UPDATE mentions SET
                    run_id = ?, source = ?, platform = ?, source_url = ?, title = ?, content_excerpt = ?,
                    published_at = ?, captured_at = ?, brand_scope = ?, product = ?, topic = ?, sentiment = ?,
                    severity = ?, confidence = ?, data_quality = ?, score = ?, num_comments = ?,
                    action_owner = ?, action_status = ?, first_seen_at = ?, last_seen_at = ?,
                    sources_json = ?, source_urls_json = ?, queries_json = ?
                WHERE id = ?
            """, (
                values[0], values[2], values[3], provenance["source_url"] or existing["source_url"],
                values[5], values[6], values[7], values[8], values[9], values[10], values[11], values[12],
                values[13], values[14], values[15], values[16], values[17], action_owner, action_status,
                first_seen, last_seen, json.dumps(sources), json.dumps(source_urls), json.dumps(queries),
                existing["id"],
            ))
            updated += 1
        conn.commit()
    finally:
        conn.close()
    print(f"[DB] Upserted mentions: {inserted} new, {updated} updated")
    return inserted, updated


def record_run(run_id, mode, result, base_dir=None):
    """Record a pipeline run in the caller's database root."""
    conn = get_connection(init_db(base_dir))
    try:
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("""
            INSERT OR REPLACE INTO run_history (
                run_id, pipeline_mode, started_at, completed_at, total_raw, total_deduped,
                sources_json, sentiment_json, topic_json, severity_json, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            run_id, mode, now, now, result.get("raw_count", 0), result.get("total", 0),
            json.dumps(result.get("by_source", {})), json.dumps(result.get("by_sentiment", {})),
            json.dumps(result.get("by_topic", {})), json.dumps(result.get("by_severity", {})), "completed",
        ))
        conn.commit()
    finally:
        conn.close()


def save_trend_snapshot(mentions, base_dir=None):
    """Save a trend snapshot in the caller's database root."""
    if not mentions:
        return
    conn = get_connection(init_db(base_dir))
    try:
        sentiments = {"positive": 0, "neutral": 0, "negative": 0, "mixed": 0}
        severities = {"critical": 0, "high": 0, "medium": 0, "low": 0}
        topics = {}
        products = {}
        for mention in mentions:
            sentiment = mention.get("sentiment", "neutral")
            severity = mention.get("severity", "low")
            topic = mention.get("topic", "other")
            product = mention.get("product", "unknown")
            sentiments[sentiment] = sentiments.get(sentiment, 0) + 1
            severities[severity] = severities.get(severity, 0) + 1
            topics[topic] = topics.get(topic, 0) + 1
            products[product] = products.get(product, 0) + 1
        total = len(mentions)
        conn.execute("""
            INSERT INTO trend_snapshots (
                snapshot_date, total_mentions, positive_pct, neutral_pct, negative_pct, mixed_pct,
                critical_count, high_count, medium_count, top_topics_json, top_products_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            datetime.now().strftime("%Y-%m-%d"), total,
            round(sentiments["positive"] / total * 100), round(sentiments["neutral"] / total * 100),
            round(sentiments["negative"] / total * 100), round(sentiments["mixed"] / total * 100),
            severities["critical"], severities["high"],
            severities["medium"], json.dumps(dict(sorted(topics.items(), key=lambda item: -item[1])[:5])),
            json.dumps(dict(sorted(products.items(), key=lambda item: -item[1])[:5])),
            datetime.now(timezone.utc).isoformat(),
        ))
        conn.commit()
    finally:
        conn.close()


def get_trend_data(days=30, base_dir=None):
    """Get trend data for charts from the supplied data root."""
    conn = get_connection(init_db(base_dir))
    try:
        rows = conn.execute("""
            SELECT snapshot_date, total_mentions, positive_pct, neutral_pct,
                   negative_pct, mixed_pct, critical_count, high_count, medium_count
            FROM trend_snapshots ORDER BY snapshot_date DESC LIMIT ?
        """, (days,)).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print("[DB] Database initialized successfully.")

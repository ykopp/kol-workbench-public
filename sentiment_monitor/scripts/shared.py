#!/usr/bin/env python3
"""
Lumos Sentiment Monitor - Shared Utilities
Centralized config loading, base_dir resolution, environment setup.
All collector and processor modules import from here instead of duplicating.
"""

import json
import os
import hashlib
from datetime import datetime, timezone
from pathlib import Path


# ── Base Directory Resolution ───────────────────────────────

def setup_base_dir():
    """
    Resolve sentiment_monitor root directory.
    Priority: LUMOS_BASE_DIR env var > auto-detect from this file's location.
    """
    env_val = os.environ.get("LUMOS_BASE_DIR")
    if env_val:
        candidate = Path(env_val)
        if candidate.exists():
            return candidate.resolve()
    # Auto-detect: go up from scripts/shared.py -> sentiment_monitor
    return Path(__file__).resolve().parent.parent


def load_env(base_dir=None):
    """
    Load environment variables from .env file at the sentiment_monitor root.
    Uses setdefault so CLI/env overrides take precedence.
    Skips if .env doesn't exist.
    """
    if base_dir is None:
        base_dir = setup_base_dir()
    env_path = base_dir / ".env"
    if not env_path.exists():
        repo_env = Path(base_dir).resolve().parent / ".env"
        if not repo_env.exists():
            return
        env_path = repo_env
    with open(env_path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, val = line.split("=", 1)
                os.environ.setdefault(key.strip(), val.strip())


# ── File I/O ────────────────────────────────────────────────

def load_jsonl(path):
    """Load a JSONL file into a list of dicts. Returns empty list on missing/invalid."""
    mentions = []
    if not path or not Path(path).exists():
        return mentions
    skipped = 0
    with open(path) as f:
        for idx, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                mentions.append(json.loads(line))
            except json.JSONDecodeError as e:
                skipped += 1
                print(f"[WARN] load_jsonl: skip corrupt line {idx} in {path}: {e}")
    if skipped:
        print(f"[WARN] load_jsonl: total {skipped} corrupt lines in {path}")
    return mentions


def save_jsonl(items, path):
    """Save a list of dicts to a JSONL file. Creates parent dirs if needed."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def compute_content_hash(*texts):
    """SHA256 hash of concatenated text parts (for dedup)."""
    return hashlib.sha256("|".join(str(t) for t in texts).encode()).hexdigest()[:16]


# ── Run ID ──────────────────────────────────────────────────

def make_run_id():
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def today_str():
    return datetime.now().strftime("%Y-%m-%d")


def now_iso():
    return datetime.now(timezone.utc).isoformat()

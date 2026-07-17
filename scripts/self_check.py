#!/usr/bin/env python3
"""Run privacy, test, compile, and data-health checks for the portable repo."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "__pycache__", ".pytest_cache"}
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".tsv", ".csv", ".yaml", ".yml", ".sh"}
FORBIDDEN_TEXT = (
    "/" + "Users" + "/",
    "liu" + "chang",
    "gh" + "p_",
    "github" + "_pat_",
    "-----BEGIN " + "PRIVATE KEY-----",
)


def repository_files() -> list[Path]:
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return files


def check_privacy() -> None:
    failures: list[str] = []
    for path in repository_files():
        relative = path.relative_to(ROOT)
        if path.name == ".env":
            failures.append(f"credential file must not be committed: {relative}")
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for marker in FORBIDDEN_TEXT:
            if marker.lower() in text.lower():
                failures.append(f"forbidden personal/secret marker {marker!r}: {relative}")

    candidate_db = ROOT / "influencer_marketing_system" / "data" / "candidates.db"
    if candidate_db.exists():
        with sqlite3.connect(candidate_db) as connection:
            row = connection.execute(
                """
                SELECT
                    SUM(CASE WHEN TRIM(COALESCE(owner, '')) <> '' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN TRIM(COALESCE(campaign_name, '')) <> '' THEN 1 ELSE 0 END),
                    SUM(CASE WHEN TRIM(COALESCE(notes, '')) <> '' THEN 1 ELSE 0 END)
                FROM candidates
                """
            ).fetchone()
        if any(row or (0, 0, 0)):
            failures.append("seed candidates.db contains owner, campaign, or free-form notes")

    if failures:
        raise SystemExit("Privacy check failed:\n- " + "\n- ".join(failures))
    print("[ok] privacy scan")


def ensure_candidate_db() -> None:
    candidate_db = ROOT / "influencer_marketing_system" / "data" / "candidates.db"
    if candidate_db.exists():
        return
    subprocess.run(
        [
            sys.executable,
            "-m",
            "influencer_marketing_system.layer3_outreach.pipeline",
            "--data-root",
            "influencer_marketing_system/data",
        ],
        cwd=ROOT,
        check=True,
    )


def ensure_demo_data() -> None:
    profiles = ROOT / "influencer_marketing_system" / "data" / "processed" / "creator_profiles.tsv"
    if profiles.exists():
        return
    subprocess.run(
        [sys.executable, "scripts/bootstrap_demo_data.py"],
        cwd=ROOT,
        check=True,
    )


def run(label: str, command: list[str]) -> None:
    print(f"[run] {label}")
    subprocess.run(command, cwd=ROOT, check=True)
    print(f"[ok] {label}")


def main() -> int:
    ensure_demo_data()
    ensure_candidate_db()
    check_privacy()
    run("compile", [sys.executable, "-m", "compileall", "-q", "influencer_marketing_system", "sentiment_monitor/scripts"])
    run(
        "data health",
        [
            sys.executable,
            "-m",
            "influencer_marketing_system.scripts.health_check",
            "--data-root",
            "influencer_marketing_system/data",
            "--json",
        ],
    )
    run("tests", [sys.executable, "-m", "pytest", "-q", "influencer_marketing_system/tests", "sentiment_monitor/tests"])
    print(json.dumps({"status": "ok", "repository": str(ROOT)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

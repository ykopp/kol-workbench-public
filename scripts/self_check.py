#!/usr/bin/env python3
"""Run privacy, test, compile, and data-health checks for the portable repo."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEXT_SUFFIXES = {".py", ".md", ".txt", ".json", ".jsonl", ".tsv", ".csv", ".yaml", ".yml", ".sh"}
FORBIDDEN_TEXT = (
    "/" + "Users" + "/",
    "liu" + "chang",
    "gh" + "p_",
    "github" + "_pat_",
    "-----BEGIN " + "PRIVATE KEY-----",
)


def repository_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return [ROOT / item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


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


def check_simulated_shortlist() -> None:
    """Exercise the production parser/export path without network or real data."""
    with tempfile.TemporaryDirectory(prefix="lumos-kol-self-check-") as temp_dir:
        root = Path(temp_dir)
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "influencer_marketing_system.scripts.team_quickstart",
                "--platform",
                "instagram",
                "--market",
                "North America",
                "--topic",
                "smart bike helmet, urban cycling",
                "--max-results",
                "10",
                "--max-queries",
                "4",
                "--data-root",
                str(root / "data"),
                "--output-dir",
                str(root / "exports"),
                "--simulate",
                "--no-persist",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(result.stdout)
        rows = payload.get("rows", [])
        if len(rows) != 10:
            raise SystemExit(f"Simulation shortlist expected 10 rows, found {len(rows)}")
        for key in ("csv_path", "tsv_path", "diagnostics_path"):
            if not Path(payload.get(key, "")).is_file():
                raise SystemExit(f"Simulation shortlist did not create {key}")
        if (root / "data" / "processed" / "discovery_candidates.tsv").exists():
            raise SystemExit("Simulation shortlist unexpectedly modified the discovery pool")
    print("[ok] simulated KOL shortlist: 10 rows")


def main() -> int:
    ensure_demo_data()
    ensure_candidate_db()
    check_privacy()
    run("compile", [sys.executable, "-m", "compileall", "-q", "influencer_marketing_system", "sentiment_monitor/scripts"])
    check_simulated_shortlist()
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

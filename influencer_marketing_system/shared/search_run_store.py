"""Privacy-safe, bounded journal for manually triggered KOL searches."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


RUN_STATUSES = {"running", "success", "partial", "failed"}
_FINISHED_STATUSES = RUN_STATUSES - {"running"}
_THREAD_LOCKS: dict[str, threading.RLock] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def candidate_fingerprint(row: dict[str, Any]) -> str:
    """Return a stable identity hash without storing a handle or profile URL."""
    platform = str(row.get("platform") or "").strip().lower()
    identity = str(
        row.get("creator_id")
        or row.get("profile_url")
        or row.get("handle")
        or row.get("name")
        or ""
    ).strip().lower()
    if not identity:
        return ""
    return hashlib.sha256(f"{platform}|{identity}".encode("utf-8")).hexdigest()[:24]


class SearchRunStore:
    """Persist a small audit journal under ``processed/search_runs.jsonl``."""

    def __init__(
        self,
        data_root: Path | str,
        *,
        max_runs: int = 200,
        path: Path | str | None = None,
    ) -> None:
        self.data_root = Path(data_root)
        self.path = Path(path) if path else self.data_root / "processed" / "search_runs.jsonl"
        self.max_runs = max(1, min(int(max_runs), 2000))
        self._lock_path = self.path.with_suffix(self.path.suffix + ".lock")

    @property
    def _thread_lock(self) -> threading.RLock:
        key = str(self.path.resolve())
        with _THREAD_LOCKS_GUARD:
            return _THREAD_LOCKS.setdefault(key, threading.RLock())

    @contextmanager
    def _exclusive_lock(self, timeout: float = 5.0) -> Iterator[None]:
        """Use a portable lock file so concurrent manual runs do not lose records."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + timeout
        with self._thread_lock:
            while True:
                try:
                    descriptor = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(descriptor, str(os.getpid()).encode("ascii", errors="ignore"))
                    os.close(descriptor)
                    break
                except FileExistsError:
                    try:
                        stale = time.time() - self._lock_path.stat().st_mtime > 60
                    except FileNotFoundError:
                        continue
                    if stale:
                        self._lock_path.unlink(missing_ok=True)
                        continue
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"Timed out waiting for search-run journal: {self.path.name}")
                    time.sleep(0.02)
            try:
                yield
            finally:
                self._lock_path.unlink(missing_ok=True)

    def _sanitize_text(self, value: Any, limit: int = 500) -> str:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        text = re.sub(
            r"(?i)\b(api[_-]?key|access[_-]?token|token|secret|password)\s*[=:]\s*[^\s,;]+",
            r"\1=[REDACTED]",
            text,
        )
        text = re.sub(r"/(Users|home)/[^/\s]+", "~", text)
        text = re.sub(r"[A-Za-z]:\\Users\\[^\\\s]+", "~", text)
        text = re.sub(r"(?<![:/\w])/(?!/)[^\s,;]+", "[PATH]", text)
        text = re.sub(
            r"(?i)https?://(?:www\.)?(?:instagram\.com|tiktok\.com|youtube\.com|youtu\.be)/[^\s,;]+",
            "[SOCIAL_URL]",
            text,
        )
        text = re.sub(
            r"(?i)(?<![\w@])@(?:[a-z0-9_][a-z0-9._-]{1,29})\b",
            "@[REDACTED]",
            text,
        )
        return text[:limit]

    def _sanitize(self, value: Any, *, depth: int = 0) -> Any:
        if depth > 4:
            return "[truncated]"
        if isinstance(value, dict):
            return {
                self._sanitize_text(key, 80): self._sanitize(item, depth=depth + 1)
                for key, item in list(value.items())[:50]
            }
        if isinstance(value, (list, tuple, set)):
            return [self._sanitize(item, depth=depth + 1) for item in list(value)[:100]]
        if isinstance(value, (int, float, bool)) or value is None:
            return value
        return self._sanitize_text(value)

    def _artifact_path(self, value: Path | str | None) -> str:
        if not value:
            return ""
        path = Path(value)
        try:
            return str(path.resolve().relative_to(self.data_root.resolve()))
        except (OSError, ValueError):
            return path.name

    def _read_unlocked(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        rows: list[dict[str, Any]] = []
        with self.path.open("r", encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get("run_id"):
                    rows.append(row)
        return rows

    def _write_unlocked(self, rows: list[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        retained = rows[-self.max_runs :]
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                for row in retained:
                    stream.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary_name, self.path)
        finally:
            Path(temporary_name).unlink(missing_ok=True)

    def start_run(
        self,
        *,
        platform: str,
        market: str,
        topic_summary: str,
        targeting_summary: str = "",
        source_mode: str = "free_public_web",
        run_id: str | None = None,
    ) -> dict[str, Any]:
        record = {
            "schema_version": 1,
            "run_id": run_id or uuid.uuid4().hex,
            "platform": self._sanitize_text(platform, 40).lower(),
            "market": self._sanitize_text(market, 120),
            "topic_summary": self._sanitize_text(topic_summary, 300),
            "targeting_summary": self._sanitize_text(targeting_summary or "none", 500),
            "status": "running",
            "started_at": _utc_now(),
            "finished_at": "",
            "candidate_count": 0,
            "excluded_count": 0,
            "current_stage": "initializing",
            "source_mode": self._sanitize_text(source_mode, 80),
            "from_cache": False,
            "source_diagnostics": {},
            "query_diagnostics": [],
            "warnings": [],
            "artifact_paths": {},
            "candidate_fingerprints": [],
            "comparison": {},
            "error": "",
        }
        with self._exclusive_lock():
            rows = [row for row in self._read_unlocked() if row.get("run_id") != record["run_id"]]
            rows.append(record)
            self._write_unlocked(rows)
        return dict(record)

    def update_stage(self, run_id: str, stage: str) -> dict[str, Any] | None:
        return self._update(run_id, {"current_stage": self._sanitize_text(stage, 80)})

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        candidate_count: int = 0,
        excluded_count: int = 0,
        source_mode: str = "",
        from_cache: bool = False,
        source_diagnostics: dict[str, Any] | None = None,
        query_diagnostics: Iterable[dict[str, Any]] = (),
        warnings: Iterable[str] = (),
        artifact_paths: dict[str, Path | str] | None = None,
        candidate_rows: Iterable[dict[str, Any]] = (),
        error: str = "",
    ) -> dict[str, Any] | None:
        if status not in _FINISHED_STATUSES:
            raise ValueError("finished status must be success, partial or failed")
        fingerprints = sorted(
            {fingerprint for row in candidate_rows if (fingerprint := candidate_fingerprint(row))}
        )
        updates = {
            "status": status,
            "finished_at": _utc_now(),
            "candidate_count": max(0, int(candidate_count)),
            "excluded_count": max(0, int(excluded_count)),
            "current_stage": "completed" if status != "failed" else "failed",
            "from_cache": bool(from_cache),
            "source_diagnostics": self._sanitize(source_diagnostics or {}),
            "query_diagnostics": self._sanitize(list(query_diagnostics)),
            "warnings": self._sanitize(list(warnings)),
            "artifact_paths": {
                self._sanitize_text(key, 80): self._artifact_path(path)
                for key, path in (artifact_paths or {}).items()
            },
            "candidate_fingerprints": fingerprints,
            "error": self._sanitize_text(error, 500),
        }
        if source_mode:
            updates["source_mode"] = self._sanitize_text(source_mode, 80)
        return self._update(run_id, updates, add_comparison=True)

    def _update(
        self,
        run_id: str,
        updates: dict[str, Any],
        *,
        add_comparison: bool = False,
    ) -> dict[str, Any] | None:
        with self._exclusive_lock():
            rows = self._read_unlocked()
            target_index = next(
                (index for index, row in enumerate(rows) if row.get("run_id") == run_id), None
            )
            if target_index is None:
                return None
            updated = {**rows[target_index], **updates}
            if add_comparison:
                previous = next(
                    (
                        row
                        for row in reversed(rows[:target_index])
                        if row.get("platform") == updated.get("platform")
                        and row.get("market") == updated.get("market")
                        and row.get("topic_summary") == updated.get("topic_summary")
                        and row.get("targeting_summary") == updated.get("targeting_summary")
                        and row.get("status") in {"success", "partial"}
                    ),
                    None,
                )
                if previous:
                    updated["comparison"] = self._comparison(updated, previous)
            rows[target_index] = updated
            self._write_unlocked(rows)
            return dict(updated)

    def recent_runs(
        self,
        limit: int = 20,
        *,
        platform: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        rows = self._read_unlocked()
        if platform:
            rows = [row for row in rows if row.get("platform") == platform.strip().lower()]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        return [dict(row) for row in reversed(rows[-max(0, min(int(limit), self.max_runs)) :])]

    def expire_stale_runs(self, max_age_seconds: float = 180.0) -> int:
        """Mark abandoned running records failed after the bounded search window."""
        threshold = max(60.0, float(max_age_seconds))
        now = datetime.now(timezone.utc)
        expired = 0
        with self._exclusive_lock():
            rows = self._read_unlocked()
            for row in rows:
                if row.get("status") != "running":
                    continue
                try:
                    started_at = datetime.fromisoformat(str(row.get("started_at") or ""))
                    if started_at.tzinfo is None:
                        started_at = started_at.replace(tzinfo=timezone.utc)
                except (TypeError, ValueError):
                    started_at = datetime.fromtimestamp(0, tz=timezone.utc)
                if (now - started_at).total_seconds() <= threshold:
                    continue
                row.update(
                    {
                        "status": "failed",
                        "finished_at": _utc_now(),
                        "current_stage": "failed",
                        "error": "Search was interrupted before completion",
                    }
                )
                expired += 1
            if expired:
                self._write_unlocked(rows)
        return expired

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        return next((row for row in reversed(self._read_unlocked()) if row.get("run_id") == run_id), None)

    @staticmethod
    def _comparison(current: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
        current_ids = set(current.get("candidate_fingerprints") or [])
        previous_ids = set(previous.get("candidate_fingerprints") or [])
        return {
            "previous_run_id": previous.get("run_id", ""),
            "new_count": len(current_ids - previous_ids),
            "repeated_count": len(current_ids & previous_ids),
            "missing_count": len(previous_ids - current_ids),
        }

    def compare_runs(self, current_run_id: str, previous_run_id: str) -> dict[str, Any]:
        current = self.get_run(current_run_id)
        previous = self.get_run(previous_run_id)
        if current is None or previous is None:
            raise KeyError("Both search run IDs must exist")
        return self._comparison(current, previous)

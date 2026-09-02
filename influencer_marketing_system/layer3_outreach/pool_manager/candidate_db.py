"""Candidate database management via SQLite.

Provides CRUD operations, status workflow, and query capabilities
for the KOL/KOC outreach candidate pool.
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional


# Status workflow
STATUS_FLOW = {
    "candidate": ["contacted"],
    "contacted": ["negotiating", "declined", "candidate"],
    "negotiating": ["active", "declined", "contacted"],
    "active": ["completed", "declined"],
    "completed": ["active", "candidate"],
    "declined": ["candidate"],
}


class CandidateDB:
    """SQLite-backed candidate pool manager."""

    def __init__(self, db_path: Optional[Path] = None):
        if db_path is None:
            db_path = _PROJECT_ROOT / "data" / "candidates.db"
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self, *, rows: bool = False) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA foreign_keys = ON")
        if rows:
            conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = self._connect()
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS candidates (
                creator_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                platform TEXT DEFAULT '',
                profile_url TEXT DEFAULT '',
                cooperation_score REAL DEFAULT 0.0,
                recency_score REAL DEFAULT 0.0,
                frequency_score REAL DEFAULT 0.0,
                brand_fit_score REAL DEFAULT 0.0,
                estimated_roi_score REAL DEFAULT 0.0,
                objective_scores TEXT DEFAULT '{}',
                recommended_objective TEXT DEFAULT '',
                scoring_confidence REAL DEFAULT 0.0,
                priority TEXT DEFAULT '',
                recommendation_reason TEXT DEFAULT '',
                suggested_collab_type TEXT DEFAULT '',
                suggested_product TEXT DEFAULT '',
                estimated_budget_usd INTEGER DEFAULT 0,
                budget_range_usd TEXT DEFAULT '',
                contact_method TEXT DEFAULT '',
                evidence_links TEXT DEFAULT '[]',
                data_quality_notes TEXT DEFAULT '',
                outreach_status TEXT DEFAULT 'candidate',
                campaign_name TEXT DEFAULT '',
                campaign_objective TEXT DEFAULT '',
                owner TEXT DEFAULT '',
                next_action TEXT DEFAULT '',
                quoted_price_usd INTEGER,
                review_metrics TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                score_detail TEXT DEFAULT '{}',
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            )
        """)
        self._ensure_columns(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS status_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                creator_id TEXT NOT NULL,
                old_status TEXT DEFAULT '',
                new_status TEXT NOT NULL,
                notes TEXT DEFAULT '',
                changed_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (creator_id) REFERENCES candidates(creator_id)
            )
        """)
        self._ensure_status_history_columns(conn)
        conn.commit()
        conn.close()

    def _ensure_columns(self, conn: sqlite3.Connection) -> None:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(candidates)").fetchall()}
        columns = {
            "platform": "TEXT DEFAULT ''",
            "profile_url": "TEXT DEFAULT ''",
            "cooperation_score": "REAL DEFAULT 0.0",
            "recency_score": "REAL DEFAULT 0.0",
            "frequency_score": "REAL DEFAULT 0.0",
            "brand_fit_score": "REAL DEFAULT 0.0",
            "estimated_roi_score": "REAL DEFAULT 0.0",
            "objective_scores": "TEXT DEFAULT '{}'",
            "recommended_objective": "TEXT DEFAULT ''",
            "scoring_confidence": "REAL DEFAULT 0.0",
            "priority": "TEXT DEFAULT ''",
            "recommendation_reason": "TEXT DEFAULT ''",
            "suggested_collab_type": "TEXT DEFAULT ''",
            "suggested_product": "TEXT DEFAULT ''",
            "estimated_budget_usd": "INTEGER DEFAULT 0",
            "budget_range_usd": "TEXT DEFAULT ''",
            "contact_method": "TEXT DEFAULT ''",
            "evidence_links": "TEXT DEFAULT '[]'",
            "data_quality_notes": "TEXT DEFAULT ''",
            "outreach_status": "TEXT DEFAULT 'candidate'",
            "campaign_name": "TEXT DEFAULT ''",
            "campaign_objective": "TEXT DEFAULT ''",
            "owner": "TEXT DEFAULT ''",
            "next_action": "TEXT DEFAULT ''",
            "quoted_price_usd": "INTEGER",
            "review_metrics": "TEXT DEFAULT ''",
            "notes": "TEXT DEFAULT ''",
            "score_detail": "TEXT DEFAULT '{}'",
            "created_at": "TEXT DEFAULT ''",
            "updated_at": "TEXT DEFAULT ''",
        }
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE candidates ADD COLUMN {name} {ddl}")

    def _ensure_status_history_columns(self, conn: sqlite3.Connection) -> None:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(status_history)").fetchall()}
        columns = {
            "old_status": "TEXT DEFAULT ''",
            "new_status": "TEXT DEFAULT ''",
            "notes": "TEXT DEFAULT ''",
            "changed_at": "TEXT DEFAULT ''",
        }
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE status_history ADD COLUMN {name} {ddl}")

    # ── CRUD ──

    def upsert(self, candidate: Dict[str, Any]) -> None:
        """Insert or update a candidate."""
        candidate = dict(candidate)
        if candidate.get("outreach_status") not in STATUS_FLOW:
            candidate["outreach_status"] = "candidate"
        conn = self._connect()
        conn.execute("""
            INSERT INTO candidates (
                creator_id, name, platform, profile_url,
                cooperation_score, recency_score, frequency_score,
                brand_fit_score, estimated_roi_score,
                objective_scores, recommended_objective, scoring_confidence,
                priority, recommendation_reason, suggested_collab_type,
                suggested_product, estimated_budget_usd, budget_range_usd,
                contact_method, evidence_links, data_quality_notes,
                outreach_status, campaign_name, campaign_objective, owner,
                next_action, quoted_price_usd, review_metrics,
                notes, score_detail, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(creator_id) DO UPDATE SET
                name = excluded.name,
                platform = excluded.platform,
                profile_url = excluded.profile_url,
                cooperation_score = excluded.cooperation_score,
                recency_score = excluded.recency_score,
                frequency_score = excluded.frequency_score,
                brand_fit_score = excluded.brand_fit_score,
                estimated_roi_score = excluded.estimated_roi_score,
                objective_scores = excluded.objective_scores,
                recommended_objective = excluded.recommended_objective,
                scoring_confidence = excluded.scoring_confidence,
                priority = excluded.priority,
                recommendation_reason = excluded.recommendation_reason,
                suggested_collab_type = excluded.suggested_collab_type,
                suggested_product = excluded.suggested_product,
                estimated_budget_usd = excluded.estimated_budget_usd,
                budget_range_usd = excluded.budget_range_usd,
                contact_method = excluded.contact_method,
                evidence_links = excluded.evidence_links,
                data_quality_notes = excluded.data_quality_notes,
                score_detail = excluded.score_detail,
                campaign_objective = COALESCE(NULLIF(candidates.campaign_objective, ''), excluded.campaign_objective),
                next_action = COALESCE(NULLIF(candidates.next_action, ''), excluded.next_action),
                updated_at = excluded.updated_at
        """, (
            candidate.get("creator_id", ""),
            candidate.get("name", ""),
            candidate.get("platform", ""),
            candidate.get("profile_url", ""),
            candidate.get("cooperation_score", 0),
            candidate.get("recency_score", 0),
            candidate.get("frequency_score", 0),
            candidate.get("brand_fit_score", 0),
            candidate.get("estimated_roi_score", 0),
            json.dumps(candidate.get("objective_scores", {}), ensure_ascii=False),
            candidate.get("recommended_objective", ""),
            candidate.get("scoring_confidence", 0),
            candidate.get("priority", ""),
            candidate.get("recommendation_reason", ""),
            candidate.get("suggested_collab_type", ""),
            candidate.get("suggested_product", ""),
            candidate.get("estimated_budget_usd", 0),
            candidate.get("budget_range_usd", ""),
            candidate.get("contact_method", ""),
            json.dumps(candidate.get("evidence_links", []), ensure_ascii=False),
            candidate.get("data_quality_notes", ""),
            candidate.get("outreach_status", "candidate"),
            candidate.get("campaign_name", ""),
            candidate.get("campaign_objective", ""),
            candidate.get("owner", ""),
            candidate.get("next_action", ""),
            candidate.get("quoted_price_usd"),
            candidate.get("review_metrics", ""),
            candidate.get("notes", ""),
            json.dumps(candidate.get("score_detail", {}), ensure_ascii=False),
            datetime.now().isoformat(),
        ))
        conn.commit()
        conn.close()

    def batch_upsert(self, candidates: List[Dict[str, Any]]) -> int:
        """Upsert multiple candidates. Returns count."""
        for c in candidates:
            self.upsert(c)
        return len(candidates)

    def remove_stale_candidates(
        self,
        active_creator_ids: List[str],
        removable_statuses: Optional[List[str]] = None,
    ) -> int:
        """Remove old generated candidates that are not part of the current run.

        Only rows in removable statuses are deleted so active outreach work is
        preserved across rescoring runs.
        """
        removable_statuses = removable_statuses or ["candidate"]
        active_ids = [creator_id for creator_id in active_creator_ids if creator_id]
        conn = self._connect()
        try:
            where = []
            params: list[Any] = []
            if active_ids:
                placeholders = ", ".join("?" for _ in active_ids)
                where.append(f"creator_id NOT IN ({placeholders})")
                params.extend(active_ids)
            if removable_statuses:
                placeholders = ", ".join("?" for _ in removable_statuses)
                where.append(f"outreach_status IN ({placeholders})")
                params.extend(removable_statuses)
            if not where:
                return 0

            stale_ids = [
                row[0]
                for row in conn.execute(
                    f"SELECT creator_id FROM candidates WHERE {' AND '.join(where)}",
                    params,
                ).fetchall()
            ]
            if not stale_ids:
                return 0
            placeholders = ", ".join("?" for _ in stale_ids)
            conn.execute(f"DELETE FROM status_history WHERE creator_id IN ({placeholders})", stale_ids)
            conn.execute(f"DELETE FROM candidates WHERE creator_id IN ({placeholders})", stale_ids)
            conn.commit()
            return len(stale_ids)
        finally:
            conn.close()

    def get(self, creator_id: str) -> Optional[Dict[str, Any]]:
        """Get a single candidate by ID."""
        conn = self._connect(rows=True)
        row = conn.execute(
            "SELECT * FROM candidates WHERE creator_id = ?", (creator_id,)
        ).fetchone()
        conn.close()
        return self._decode_row(dict(row)) if row else None

    def query(
        self,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        platform: Optional[str] = None,
        min_score: Optional[float] = None,
        sort_by: str = "cooperation_score",
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Query candidates with filters."""
        conn = self._connect(rows=True)

        where = ["1=1"]
        params: list = []

        if status:
            where.append("outreach_status = ?")
            params.append(status)
        if priority:
            where.append("priority = ?")
            params.append(priority)
        if platform:
            where.append("platform = ?")
            params.append(platform)
        if min_score is not None:
            where.append("cooperation_score >= ?")
            params.append(min_score)

        valid_sort = {"cooperation_score", "updated_at", "name", "estimated_budget_usd"}
        order = sort_by if sort_by in valid_sort else "cooperation_score"

        query = f"SELECT * FROM candidates WHERE {' AND '.join(where)} ORDER BY {order} DESC LIMIT ?"
        params.append(limit)

        rows = conn.execute(query, params).fetchall()
        conn.close()
        return [self._decode_row(dict(r)) for r in rows]

    @staticmethod
    def _decode_row(row: Dict[str, Any]) -> Dict[str, Any]:
        for field, fallback in (
            ("objective_scores", {}),
            ("evidence_links", []),
            ("score_detail", {}),
        ):
            value = row.get(field)
            if not isinstance(value, str):
                continue
            try:
                parsed = json.loads(value)
            except (TypeError, ValueError, json.JSONDecodeError):
                parsed = fallback
            row[field] = parsed if isinstance(parsed, type(fallback)) else fallback
        return row

    # ── Status workflow ──

    def update_status(self, creator_id: str, new_status: str, notes: str = "") -> bool:
        """Update candidate status with workflow validation."""
        if new_status not in STATUS_FLOW:
            return False

        conn = self._connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT outreach_status FROM candidates WHERE creator_id = ?",
                (creator_id,),
            ).fetchone()
            if not row:
                conn.rollback()
                return False
            old_status = row[0]
            if old_status not in STATUS_FLOW or new_status not in STATUS_FLOW[old_status]:
                conn.rollback()
                return False

            changed_at = datetime.now().isoformat()
            updated = conn.execute(
                """
                UPDATE candidates
                SET outreach_status = ?, updated_at = ?
                WHERE creator_id = ? AND outreach_status = ?
                """,
                (new_status, changed_at, creator_id, old_status),
            )
            if updated.rowcount != 1:
                conn.rollback()
                return False
            conn.execute(
                """
                INSERT INTO status_history
                    (creator_id, old_status, new_status, notes, changed_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (creator_id, old_status, new_status, notes, changed_at),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def history(self, creator_id: str) -> List[Dict[str, Any]]:
        """Return status transition history for a candidate."""
        conn = self._connect(rows=True)
        rows = conn.execute(
            """
            SELECT creator_id, old_status, new_status, notes, changed_at
            FROM status_history
            WHERE creator_id = ?
            ORDER BY id ASC
            """,
            (creator_id,),
        ).fetchall()
        conn.close()
        return [dict(row) for row in rows]

    def update_operations(self, creator_id: str, fields: Dict[str, Any]) -> bool:
        """Update editable campaign operations fields for a candidate."""
        if not self.get(creator_id):
            return False

        allowed_fields = {
            "campaign_name",
            "campaign_objective",
            "owner",
            "next_action",
            "quoted_price_usd",
            "review_metrics",
            "notes",
        }
        updates = {key: value for key, value in fields.items() if key in allowed_fields}
        if not updates:
            return False

        if "quoted_price_usd" in updates and updates["quoted_price_usd"] in ("", None):
            updates["quoted_price_usd"] = None

        assignments = ", ".join(f"{key} = ?" for key in updates)
        values = list(updates.values())
        values.extend([datetime.now().isoformat(), creator_id])

        conn = self._connect()
        conn.execute(
            f"UPDATE candidates SET {assignments}, updated_at = ? WHERE creator_id = ?",
            values,
        )
        conn.commit()
        conn.close()
        return True

    def delete(self, creator_id: str) -> bool:
        """Remove a candidate."""
        conn = self._connect()
        conn.execute("DELETE FROM candidates WHERE creator_id = ?", (creator_id,))
        conn.execute("DELETE FROM status_history WHERE creator_id = ?", (creator_id,))
        deleted = conn.total_changes > 0
        conn.commit()
        conn.close()
        return deleted

    # ── Stats ──

    def stats(self) -> Dict[str, Any]:
        """Get pool statistics."""
        conn = self._connect(rows=True)

        total = conn.execute("SELECT COUNT(*) as c FROM candidates").fetchone()["c"]

        status_counts = {}
        for row in conn.execute(
            "SELECT outreach_status, COUNT(*) as c FROM candidates GROUP BY outreach_status"
        ).fetchall():
            status_counts[row["outreach_status"]] = row["c"]

        priority_counts = {}
        for row in conn.execute(
            "SELECT priority, COUNT(*) as c FROM candidates GROUP BY priority"
        ).fetchall():
            if row["priority"]:
                priority_counts[row["priority"]] = row["c"]

        avg_score = conn.execute(
            "SELECT AVG(cooperation_score) as avg FROM candidates"
        ).fetchone()["avg"]

        conn.close()

        return {
            "total": total,
            "status_counts": status_counts,
            "priority_counts": priority_counts,
            "avg_score": round(avg_score, 1) if avg_score else 0,
        }

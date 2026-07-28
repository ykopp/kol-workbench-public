"""Structured collaboration reviews and evidence-aware quality-pool scoring."""

from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .models import CollaborationReview, QualityPoolMember
from .file_lock import exclusive_file_lock
from .utils import read_json, read_jsonl, write_json, write_jsonl


SUPPORTED_OBJECTIVES = {
    "awareness",
    "review_authority",
    "conversion",
    "competitor_audience",
}
_COMPONENT_WEIGHTS = {
    "outcome": 0.35,
    "cost_efficiency": 0.20,
    "content_quality": 0.20,
    "execution": 0.15,
    "brand_fit": 0.10,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _optional_number(value: Any, *, low: float | None = None, high: float | None = None) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        number = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if low is not None:
        number = max(low, number)
    if high is not None:
        number = min(high, number)
    return number


def _ratio_score(actual: Any, target: Any, *, lower_is_better: bool = False) -> Optional[float]:
    actual_number = _optional_number(actual, low=0)
    target_number = _optional_number(target, low=0)
    if actual_number is None or target_number in (None, 0):
        return None
    if lower_is_better and actual_number == 0:
        return 100.0
    ratio = target_number / actual_number if lower_is_better else actual_number / target_number
    return round(max(0.0, min(ratio, 1.0)) * 100, 2)


def _review_id(review: dict[str, Any]) -> str:
    identity = "|".join(
        str(review.get(field) or "").strip().lower()
        for field in ("creator_id", "campaign_name", "campaign_objective", "completed_at")
    )
    return f"collab_{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:20]}"


def normalize_collaboration_review(value: CollaborationReview | dict[str, Any]) -> CollaborationReview:
    """Normalize one review while preserving unavailable metrics as unknown."""
    raw = asdict(value) if isinstance(value, CollaborationReview) else dict(value)
    objective = str(raw.get("campaign_objective") or "").strip().lower()
    if objective not in SUPPORTED_OBJECTIVES:
        raise ValueError(f"Unsupported campaign objective: {objective or 'missing'}")
    for field in (
        "cost_usd",
        "primary_metric_actual",
        "primary_metric_target",
        "cost_per_result_actual",
        "cost_per_result_target",
    ):
        raw[field] = _optional_number(raw.get(field), low=0)
    for field in ("content_quality_score", "execution_score", "brand_fit_score"):
        raw[field] = _optional_number(raw.get(field), low=0, high=100)
    links = raw.get("evidence_links") or []
    if isinstance(links, str):
        links = [item.strip() for item in links.replace("\n", "|").split("|") if item.strip()]
    raw["evidence_links"] = list(dict.fromkeys(str(item).strip() for item in links if str(item).strip()))
    raw["campaign_objective"] = objective
    raw["review_id"] = str(raw.get("review_id") or "").strip() or _review_id(raw)
    raw["reviewed_at"] = str(raw.get("reviewed_at") or "").strip() or _utc_now()
    raw["compliance_risk"] = bool(raw.get("compliance_risk"))
    return CollaborationReview(
        **{key: raw.get(key, field.default) for key, field in CollaborationReview.__dataclass_fields__.items()}
    )


def score_collaboration_review(review: CollaborationReview | dict[str, Any]) -> dict[str, Any]:
    """Score one collaboration against its declared target, never against missing data."""
    normalized = normalize_collaboration_review(review)
    components: dict[str, Optional[float]] = {
        "outcome": _ratio_score(
            normalized.primary_metric_actual,
            normalized.primary_metric_target,
        ),
        "cost_efficiency": _ratio_score(
            normalized.cost_per_result_actual,
            normalized.cost_per_result_target,
            lower_is_better=True,
        ),
        "content_quality": normalized.content_quality_score,
        "execution": normalized.execution_score,
        "brand_fit": normalized.brand_fit_score,
    }
    known_weight = sum(_COMPONENT_WEIGHTS[key] for key, score in components.items() if score is not None)
    quality_score = (
        sum(float(score) * _COMPONENT_WEIGHTS[key] for key, score in components.items() if score is not None)
        / known_weight
        if known_weight
        else None
    )
    evidence_bonus = 0.10 if normalized.evidence_links else 0.0
    confidence = min(1.0, known_weight * 0.90 + evidence_bonus)
    return {
        "review": asdict(normalized),
        "quality_score": round(quality_score, 2) if quality_score is not None else None,
        "evidence_confidence": round(confidence, 2),
        "component_scores": components,
        "known_component_count": sum(score is not None for score in components.values()),
    }


def _segment_key(review: CollaborationReview) -> str:
    values = (
        review.campaign_objective or "unknown",
        review.product or "all_products",
        review.market or "global",
        review.platform or "unknown",
    )
    return "|".join(str(value).strip().lower().replace("|", "/") for value in values)


def build_quality_pool(
    reviews: Iterable[CollaborationReview | dict[str, Any]],
    *,
    quality_threshold: float = 75.0,
    cooldown_days: int = 180,
) -> list[QualityPoolMember]:
    """Aggregate completed collaborations into segmented, confidence-aware pool entries."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for value in reviews:
        scored = score_collaboration_review(value)
        review = CollaborationReview(**scored["review"])
        grouped[(review.creator_id, _segment_key(review))].append(scored)

    members: list[QualityPoolMember] = []
    for (creator_id, segment_key), rows in grouped.items():
        review_rows = [CollaborationReview(**row["review"]) for row in rows]
        valid_scores = [float(row["quality_score"]) for row in rows if row["quality_score"] is not None]
        quality_score = sum(valid_scores) / len(valid_scores) if valid_scores else None
        base_confidence = (
            sum(float(row["evidence_confidence"]) for row in rows) / len(rows)
            if rows
            else 0.0
        )
        sample_factor = 0.65 if len(rows) == 1 else 0.85 if len(rows) == 2 else 1.0
        confidence = round(base_confidence * sample_factor, 2)
        has_risk = any(review.compliance_risk for review in review_rows)
        if has_risk:
            grade = "excluded"
        elif quality_score is not None and quality_score >= quality_threshold and len(rows) >= 2 and confidence >= 0.60:
            grade = "proven"
        elif quality_score is not None and quality_score >= quality_threshold and confidence >= 0.35:
            grade = "promising"
        else:
            grade = "observe"

        latest = max(
            review_rows,
            key=lambda review: review.completed_at or review.reviewed_at,
        )
        last_at = latest.completed_at or latest.reviewed_at
        cooldown_until = ""
        try:
            completed = datetime.fromisoformat(last_at.replace("Z", "+00:00"))
            cooldown_until = (completed + timedelta(days=max(0, cooldown_days))).date().isoformat()
        except (TypeError, ValueError):
            pass
        component_scores: dict[str, Optional[float]] = {}
        for component in _COMPONENT_WEIGHTS:
            values = [
                float(row["component_scores"][component])
                for row in rows
                if row["component_scores"].get(component) is not None
            ]
            component_scores[component] = round(sum(values) / len(values), 2) if values else None
        evidence_links = list(
            dict.fromkeys(
                link
                for review in review_rows
                for link in review.evidence_links
                if link
            )
        )
        members.append(
            QualityPoolMember(
                creator_id=creator_id,
                creator_name=latest.creator_name,
                platform=latest.platform,
                profile_url=latest.profile_url,
                segment_key=segment_key,
                campaign_objective=latest.campaign_objective,
                product=latest.product,
                market=latest.market,
                quality_score=round(quality_score, 2) if quality_score is not None else None,
                evidence_confidence=confidence,
                collaboration_count=len(rows),
                grade=grade,
                component_scores=component_scores,
                evidence_links=evidence_links[:10],
                last_collaboration_at=last_at,
                cooldown_until=cooldown_until,
                exclusion_reason="compliance_risk" if has_risk else "",
                updated_at=_utc_now(),
            )
        )
    return sorted(
        members,
        key=lambda member: (
            member.grade == "proven",
            member.grade == "promising",
            member.quality_score if member.quality_score is not None else -1,
            member.evidence_confidence,
        ),
        reverse=True,
    )


class CollaborationReviewStore:
    """Atomic local persistence for collaboration reviews and derived pool membership."""

    def __init__(self, data_root: Path | str):
        self.data_root = Path(data_root)
        self.reviews_path = self.data_root / "processed" / "collaboration_reviews.jsonl"
        self.pool_path = self.data_root / "processed" / "quality_pool.json"
        self.lock_path = self.data_root / "processed" / ".collaboration_reviews.lock"

    def load_reviews(self) -> list[CollaborationReview]:
        rows: list[CollaborationReview] = []
        for row in read_jsonl(self.reviews_path):
            try:
                rows.append(normalize_collaboration_review(row))
            except ValueError:
                continue
        return rows

    def upsert_review(self, review: CollaborationReview | dict[str, Any]) -> CollaborationReview:
        normalized = normalize_collaboration_review(review)
        with exclusive_file_lock(self.lock_path):
            existing = {item.review_id: item for item in self.load_reviews()}
            existing[normalized.review_id] = normalized
            reviews = list(existing.values())
            write_jsonl(self.reviews_path, [asdict(item) for item in reviews])
            members = build_quality_pool(reviews)
            self._write_quality_pool(members)
        return normalized

    def refresh_quality_pool(self) -> list[QualityPoolMember]:
        with exclusive_file_lock(self.lock_path):
            members = build_quality_pool(self.load_reviews())
            self._write_quality_pool(members)
        return members

    def _write_quality_pool(self, members: list[QualityPoolMember]) -> None:
        write_json(
            self.pool_path,
            {
                "schema_version": 1,
                "generated_at": _utc_now(),
                "members": [asdict(member) for member in members],
            },
        )

    def load_quality_pool(self, *, grades: Iterable[str] = ("proven", "promising")) -> list[QualityPoolMember]:
        document = read_json(self.pool_path)
        if not isinstance(document, dict) or not isinstance(document.get("members"), list):
            members = self.refresh_quality_pool()
        else:
            members = [
                QualityPoolMember(
                    **{
                        key: row.get(key, field.default)
                        for key, field in QualityPoolMember.__dataclass_fields__.items()
                    }
                )
                for row in document["members"]
                if isinstance(row, dict)
            ]
        allowed = set(grades)
        return [member for member in members if member.grade in allowed]

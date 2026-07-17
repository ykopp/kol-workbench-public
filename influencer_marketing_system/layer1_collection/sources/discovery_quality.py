"""Quality summaries for social discovery candidates."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any, Iterable

from influencer_marketing_system.shared.models import CreatorProfile


def summarize_profiles(
    profiles: Iterable[CreatorProfile],
    platform: str = "instagram",
    diagnostics: dict[str, Any] | None = None,
) -> dict:
    rows = [p for p in profiles if p.platform == platform]
    missing_followers = sum(1 for p in rows if p.followers is None)
    missing_profile_url = sum(1 for p in rows if not p.profile_url)
    needs_review = sum(
        1
        for p in rows
        if "needs review" in (p.market or "").lower()
        or "verify manually" in (p.bio or "").lower()
        or p.confidence < 0.65
    )
    sources = Counter(p.source or "unknown" for p in rows)
    markets = Counter(p.market or "Unknown" for p in rows)
    summary = {
        "generated_at": datetime.now().isoformat(),
        "platform": platform,
        "candidate_count": len(rows),
        "missing_followers_count": missing_followers,
        "missing_followers_ratio": round(missing_followers / len(rows), 4) if rows else 0,
        "missing_profile_url_count": missing_profile_url,
        "needs_review_count": needs_review,
        "source_breakdown": dict(sources.most_common()),
        "market_breakdown": dict(markets.most_common()),
    }
    if diagnostics:
        summary["diagnostics"] = diagnostics
    return summary

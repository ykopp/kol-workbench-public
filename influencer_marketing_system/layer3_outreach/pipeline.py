"""L3 Pipeline: Influencer outreach and evaluation orchestrator.

Runs the complete outreach pipeline:
1. Load profiles + L2 analysis data
2. Deduplicate
3. Score cooperation potential (RFM)
4. Generate recommendations with reasons
5. Upsert to candidate database
6. Export outreach shortlist
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import argparse
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.models import CreatorProfile
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.utils import write_json

from influencer_marketing_system.layer3_outreach.recommendation.engine import RecommendationEngine
from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB
from influencer_marketing_system.layer3_outreach.pool_manager.dedup import deduplicate


class L3Pipeline:
    """Orchestrates influencer outreach recommendation and evaluation."""

    def __init__(self, data_root: Optional[Path] = None):
        if data_root is None:
            data_root = _PROJECT_ROOT / "data"
        self.store = DataStore(data_root=data_root)
        self.db = CandidateDB(db_path=data_root / "candidates.db" if data_root else None)
        self.engine = RecommendationEngine()

    def run(self) -> Dict[str, Any]:
        """Run complete L3 pipeline."""
        # Load profiles
        profiles = self.store.load_creator_profiles()
        if not profiles:
            return {"error": "No profiles. Run L1 pipeline first."}

        # Load L2 analysis if available
        analysis_data = {}
        warnings: list[str] = []
        analysis_path = self.store.processed / "analysis_results.json"
        if analysis_path.exists():
            try:
                l2_data = self.store.load_analysis_document(analysis_path)
                for cr in l2_data.get("creator_results", []):
                    creator_id = cr.get("creator_id")
                    if not creator_id:
                        warnings.append("L2 analysis row missing creator_id; row skipped")
                        continue
                    detail = cr.get("score_detail", {})
                    analysis_data[creator_id] = {
                        "content_quality_score": cr.get("content_quality_score", 0),
                        "content_spread_score": cr.get("content_spread_score", 0),
                        "audience_match_score": cr.get("audience_match_score", 0),
                        "content_quality": detail.get("content_quality", cr.get("content_quality", {})),
                        "content_spread": detail.get("content_spread", cr.get("content_spread", {})),
                        "audience_match": detail.get("audience_match", cr.get("audience_match", {})),
                        "composite_score": cr.get("composite_score", 0),
                        "scoring_confidence": cr.get("scoring_confidence", 0.5),
                        "data_quality_flags": cr.get("data_quality_flags", []),
                        "data_quality_notes": cr.get("data_quality_notes", ""),
                        "evidence_links": cr.get("evidence_links", []),
                        "score_detail": detail,
                    }
            except Exception as exc:
                warnings.append(f"L2 analysis load failed; recommendations use profile-only scoring: {str(exc)[:180]}")
        else:
            warnings.append("L2 analysis_results.json not found; recommendations use profile-only scoring")

        # 1. Dedup
        unique_profiles, removed = deduplicate(
            profiles,
            strict=True,
            preferred_creator_ids=set(analysis_data),
        )
        unique_creator_ids = {p.creator_id for p in unique_profiles if p.creator_id}
        covered_creator_ids = unique_creator_ids.intersection(analysis_data.keys())
        missing_l2_count = max(len(unique_creator_ids) - len(covered_creator_ids), 0)
        analysis_coverage_ratio = (
            round(len(covered_creator_ids) / len(unique_creator_ids), 4)
            if unique_creator_ids
            else 0
        )
        if missing_l2_count:
            warnings.append(
                "L2 analysis coverage incomplete; "
                f"{missing_l2_count}/{len(unique_creator_ids)} unique creators use profile-only scoring"
            )

        # 2. Generate recommendations
        print(f"[L3] Scoring {len(unique_profiles)} unique profiles...")
        recommendations = self.engine.recommend(
            unique_profiles,
            analysis_data,
            top_n=len(unique_profiles),
        )

        # 3. Upsert to candidate DB
        print(f"[L3] Upserting {len(recommendations)} candidates to database...")
        self.db.batch_upsert(recommendations)
        stale_removed = self.db.remove_stale_candidates(
            [r.get("creator_id", "") for r in recommendations],
            removable_statuses=["candidate"],
        )
        if stale_removed:
            print(f"[L3] Removed {stale_removed} stale unworked candidates")

        # 4. Export shortlist
        shortlist = [r for r in recommendations if r["priority"] in ("P0", "P1")]
        shortlist_path = self.store.processed / "outreach_shortlist.json"
        write_json(shortlist_path, shortlist)

        # 5. Stats
        stats = self.db.stats()

        result = {
            "generated_at": datetime.now().isoformat(),
            "total_profiles": len(profiles),
            "unique_after_dedup": len(unique_profiles),
            "duplicates_removed": len(removed),
            "candidates_in_db": len(recommendations),
            "shortlist_count": len(shortlist),
            "data_quality": {
                "analysis_rows_loaded": len(analysis_data),
                "unique_creators_for_scoring": len(unique_creator_ids),
                "profiles_without_l2_analysis": missing_l2_count,
                "analysis_coverage_ratio": analysis_coverage_ratio,
                "stale_unworked_candidates_removed": stale_removed,
                "warnings": warnings,
            },
            "db_stats": stats,
            "recommendations": recommendations,
            "top_recommendations": recommendations[:10],
        }

        output_path = self.store.processed / "outreach_results.json"
        write_json(output_path, result)

        print(f"[L3] Complete: {len(shortlist)} shortlist candidates")
        print(f"[L3] DB stats: {stats}")
        for warning in warnings:
            print(f"[L3] Warning: {warning}")

        return result


def main(argv: Optional[List[str]] = None):
    parser = argparse.ArgumentParser(description="L3 Outreach Recommendation Pipeline")
    parser.add_argument(
        "--data-root",
        default=None,
        help="Data root directory (default: influencer_marketing_system/data)",
    )
    args = parser.parse_args(argv)

    pipeline = L3Pipeline(data_root=Path(args.data_root) if args.data_root else None)
    result = pipeline.run()

    if "error" in result:
        print(f"[L3] Error: {result['error']}")
        return 1

    print(f"\n[L3] Top 5 Recommendations:")
    for r in result.get("top_recommendations", [])[:5]:
        print(f"  {r['name']} — {r['cooperation_score']:.1f} | {r['priority']} | ${r['estimated_budget_usd']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

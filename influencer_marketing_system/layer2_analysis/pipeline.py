"""L2 Pipeline: Data analysis and insights orchestrator.

Combines all 5 analyzers and generates comprehensive reports.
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

from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import ContentMetric
from influencer_marketing_system.shared.utils import read_jsonl, write_json

from influencer_marketing_system.layer2_analysis.analyzers.content_quality import analyze_content_quality
from influencer_marketing_system.layer2_analysis.analyzers.content_spread import analyze_content_spread
from influencer_marketing_system.layer2_analysis.analyzers.competitor_strategy import analyze_competitor_strategy
from influencer_marketing_system.layer2_analysis.analyzers.audience_match import analyze_audience_match
from influencer_marketing_system.layer2_analysis.analyzers.industry_trend import analyze_industry_trends


class L2Pipeline:
    """Orchestrates data analysis across all 5 dimensions."""

    def __init__(self, data_root: Optional[Path] = None):
        if data_root is None:
            data_root = _PROJECT_ROOT / "data"
        self.store = DataStore(data_root=data_root)

    def run(self) -> Dict[str, Any]:
        """Run all analyzers and return comprehensive results."""
        # Load data
        profiles = self.store.load_creator_profiles()
        if not profiles:
            return {"error": "No profiles found. Run L1 pipeline first."}

        # Convert to dict list for easy manipulation
        profile_dicts = [p.to_dict() for p in profiles]
        content_by_creator = self._load_content_by_creator()
        quality_summary = self.store.raw / "data_quality_summary.json"
        data_quality = json.loads(quality_summary.read_text(encoding="utf-8")) if quality_summary.exists() else {}

        # Load existing rankings for scores
        ranking_path = self.store.processed / "creator_ranking.json"
        score_map: Dict[str, Dict[str, Any]] = {}
        if ranking_path.exists():
            rankings = json.loads(ranking_path.read_text(encoding="utf-8"))
            score_map = {r["creator_id"]: r for r in rankings}
            for pdict in profile_dicts:
                r = score_map.get(pdict["creator_id"])
                if r:
                    pdict["skill_score"] = r.get("skill_score", 0)
                    pdict["grade"] = r.get("grade", "")
        else:
            for pdict in profile_dicts:
                pdict["skill_score"] = 0
                pdict["grade"] = ""

        # Run analyzers
        print("[L2] Running content quality analysis...")
        quality_results = []
        for p in profiles:
            content = content_by_creator.get(p.creator_id, [])
            quality_results.append({
                "creator_id": p.creator_id,
                "name": p.name,
                **analyze_content_quality(p, content),
            })

        print("[L2] Running content spread analysis...")
        spread_results = []
        for p in profiles:
            content = content_by_creator.get(p.creator_id, [])
            spread_results.append({
                "creator_id": p.creator_id,
                "name": p.name,
                **analyze_content_spread(p, content),
            })

        print("[L2] Running competitor strategy analysis...")
        competitor_results = analyze_competitor_strategy(profile_dicts)

        print("[L2] Running audience match analysis...")
        audience_results = []
        for p in profiles:
            audience_results.append({
                "creator_id": p.creator_id,
                "name": p.name,
                **analyze_audience_match(p, profiles),
            })

        print("[L2] Running industry trend analysis...")
        trend_results = analyze_industry_trends(profile_dicts)

        creator_results = []
        for i, p in enumerate(profiles):
            quality = quality_results[i] if i < len(quality_results) else {}
            spread = spread_results[i] if i < len(spread_results) else {}
            audience = audience_results[i] if i < len(audience_results) else {}
            skill_score = profile_dicts[i].get("skill_score", 0) or 0
            content = content_by_creator.get(p.creator_id, [])
            evidence = self._evidence_from_content(content)
            confidence = self._confidence_from_content(content)
            quality_flags = sorted({flag for c in content for flag in getattr(c, "data_quality_flags", [])})
            content_quality_score = quality.get("total_score", 0)
            content_spread_score = spread.get("total_score", 0)
            audience_match_score = audience.get("total_score", 0)
            quality_status = quality.get("quality_status", "unknown" if not content else "available")
            weighted_scores = [
                (audience_match_score, 0.25),
                (skill_score, 0.20),
            ]
            if quality_status != "unknown":
                weighted_scores.append((content_quality_score, 0.25))
            if spread.get("performance_status") != "unknown":
                weighted_scores.append((content_spread_score, 0.30))
            available_weight = sum(weight for _, weight in weighted_scores)
            composite_score = round(
                sum(score * weight for score, weight in weighted_scores) / available_weight,
                2,
            )
            creator_results.append({
                "creator_id": p.creator_id,
                "name": p.name,
                "platform": p.platform,
                "followers": p.followers,
                "market": p.market,
                "content_quality_score": content_quality_score,
                "content_spread_score": content_spread_score,
                "audience_match_score": audience_match_score,
                "skill_score": skill_score,
                "composite_score": composite_score,
                "scoring_confidence": confidence,
                "evidence_links": [e["url"] for e in evidence if e.get("url")],
                "data_quality_flags": quality_flags,
                "data_quality_notes": ", ".join(quality_flags) if quality_flags else "",
                "score_detail": {
                    "content_quality": quality,
                    "content_spread": spread,
                    "audience_match": audience,
                    "ranking": score_map.get(p.creator_id, {}) if ranking_path.exists() else {},
                    "evidence": evidence,
                    "content_count": len(content),
                    "quality_evidence_status": quality_status,
                    "performance_evidence_status": spread.get("performance_status", "unknown"),
                },
            })

        # Sort by composite score
        creator_results.sort(key=lambda r: r["composite_score"], reverse=True)

        result = {
            "analyzed_at": datetime.now().isoformat(),
            "total_creators": len(profiles),
            "creator_results": creator_results,
            "competitor_strategy": competitor_results,
            "industry_trends": trend_results,
            "data_quality": data_quality,
            "top_creators": creator_results[:10],
        }

        # Save
        output_path = self.store.processed / "analysis_results.json"
        write_json(output_path, result)
        print(f"[L2] Analysis complete. Results saved to {output_path}")

        return result

    def _load_content_by_creator(self) -> Dict[str, List[ContentMetric]]:
        """Load content metrics grouped by creator."""
        metrics_path = self.store.raw / "content_metrics.jsonl"
        if not metrics_path.exists():
            return {}

        grouped: Dict[str, List[ContentMetric]] = {}
        valid_fields = ContentMetric.__dataclass_fields__
        for row in read_jsonl(metrics_path):
            metric = ContentMetric(**{k: v for k, v in row.items() if k in valid_fields})
            grouped.setdefault(metric.creator_id, []).append(metric)
        return grouped

    @staticmethod
    def _evidence_from_content(content: List[ContentMetric]) -> List[Dict[str, Any]]:
        ranked = sorted(content, key=lambda c: c.views or 0, reverse=True)
        return [
            {
                "title": c.title,
                "url": c.url,
                "views": c.views,
                "likes": c.likes,
                "engagement_rate": c.engagement_rate,
                "published_at": c.published_at,
                "data_quality_flags": c.data_quality_flags,
            }
            for c in ranked[:3]
        ]

    @staticmethod
    def _confidence_from_content(content: List[ContentMetric]) -> float:
        if not content:
            return 0.0
        base = sum(c.confidence or 0 for c in content) / len(content)
        missing_penalty = sum(1 for c in content if c.data_quality_flags) / len(content) * 0.25
        return round(max(0.1, min(base - missing_penalty, 1.0)), 2)


def main(argv: Optional[List[str]] = None):
    """Run L2 pipeline standalone."""
    parser = argparse.ArgumentParser(description="L2 Analysis Pipeline")
    parser.add_argument(
        "--data-root",
        default=None,
        help="Data root directory (default: influencer_marketing_system/data)",
    )
    args = parser.parse_args(argv)

    pipeline = L2Pipeline(data_root=Path(args.data_root) if args.data_root else None)
    result = pipeline.run()

    if "error" in result:
        print(f"[L2] Error: {result['error']}")
        return 1

    print(f"\n[L2] Top 5 Creators:")
    for r in result.get("top_creators", [])[:5]:
        print(f"  {r['name']} — Composite: {r['composite_score']:.1f}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

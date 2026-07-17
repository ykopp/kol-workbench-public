#!/usr/bin/env python3
"""Create a clearly synthetic, portable demo dataset without overwriting user data."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from influencer_marketing_system.layer1_collection.screening.filters import ScreeningEngine
from influencer_marketing_system.layer2_analysis.pipeline import L2Pipeline
from influencer_marketing_system.layer3_outreach.pipeline import L3Pipeline
from influencer_marketing_system.shared.data_store import DataStore
from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import write_json


DEFAULT_DATA_ROOT = ROOT / "influencer_marketing_system" / "data"


def _profiles(now: datetime) -> list[CreatorProfile]:
    collected_at = now.isoformat(timespec="seconds")
    return [
        CreatorProfile(
            creator_id="youtube_demo_review_lab",
            name="Demo Review Lab",
            handle="@demo_review_lab",
            platform="youtube",
            profile_url="https://example.invalid/creators/demo-review-lab",
            followers=82000,
            total_posts=146,
            market="North America",
            content_categories=["Review", "Cycling safety"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.92,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
        CreatorProfile(
            creator_id="youtube_demo_city_gear",
            name="Demo City Gear",
            handle="@demo_city_gear",
            platform="youtube",
            profile_url="https://example.invalid/creators/demo-city-gear",
            followers=34000,
            total_posts=88,
            market="North America",
            content_categories=["Comparison", "Commuter lifestyle"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.88,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
        CreatorProfile(
            creator_id="instagram_demo_daily_commute",
            name="Demo Daily Commute",
            handle="demo_daily_commute",
            platform="instagram",
            profile_url="https://example.invalid/creators/demo-daily-commute",
            followers=47000,
            total_posts=312,
            market="North America",
            content_categories=["Lifestyle", "Urban cycling"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.82,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
        CreatorProfile(
            creator_id="instagram_demo_family_rides",
            name="Demo Family Rides",
            handle="demo_family_rides",
            platform="instagram",
            profile_url="https://example.invalid/creators/demo-family-rides",
            followers=18000,
            total_posts=201,
            market="North America",
            content_categories=["Family biking", "Safety"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.78,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
        CreatorProfile(
            creator_id="tiktok_demo_mobility_notes",
            name="Demo Mobility Notes",
            handle="demo_mobility_notes",
            platform="tiktok",
            profile_url="https://example.invalid/creators/demo-mobility-notes",
            followers=126000,
            total_posts=418,
            market="North America",
            content_categories=["Short video", "Micromobility"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.76,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
        CreatorProfile(
            creator_id="tiktok_demo_bike_hacks",
            name="Demo Bike Hacks",
            handle="demo_bike_hacks",
            platform="tiktok",
            profile_url="https://example.invalid/creators/demo-bike-hacks",
            followers=23000,
            total_posts=174,
            market="North America",
            content_categories=["Tutorial", "Cycling gear"],
            bio="Synthetic demo creator for interface evaluation only.",
            source="synthetic_demo",
            confidence=0.72,
            observed_or_inferred="Synthetic",
            collected_at=collected_at,
        ),
    ]


def _content_metrics(profiles: list[CreatorProfile], now: datetime) -> list[ContentMetric]:
    metrics: list[ContentMetric] = []
    base_views = {
        "youtube": (62000, 49000, 73000),
        "instagram": (31000, 27000, 36000),
        "tiktok": (94000, 118000, 76000),
    }
    for profile_index, profile in enumerate(profiles):
        for item_index, views in enumerate(base_views[profile.platform], start=1):
            adjusted_views = int(views * (1 - profile_index * 0.035))
            likes = max(int(adjusted_views * (0.052 - item_index * 0.004)), 1)
            metrics.append(
                ContentMetric(
                    content_id=f"{profile.creator_id}_demo_{item_index}",
                    creator_id=profile.creator_id,
                    title=f"Synthetic {profile.content_categories[0]} example {item_index}",
                    url=f"https://example.invalid/evidence/{profile.creator_id}/{item_index}",
                    platform=profile.platform,
                    content_type=profile.content_categories[0],
                    published_at=(now - timedelta(days=item_index * 12 + profile_index)).date().isoformat(),
                    views=adjusted_views,
                    likes=likes,
                    comments=max(int(likes * 0.08), 1),
                    shares=max(int(likes * 0.04), 1),
                    engagement_rate=round(likes / adjusted_views * 100, 2),
                    collected_at=now.isoformat(timespec="seconds"),
                    confidence=0.90,
                    source_file="scripts/bootstrap_demo_data.py",
                    data_quality_flags=["synthetic_demo"],
                )
            )
    return metrics


def create_demo_data(data_root: Path, *, force: bool = False) -> bool:
    store = DataStore(data_root=data_root)
    existing = store.load_creator_profiles()
    if existing and not force:
        print(f"[demo] Existing creator data found at {data_root}; demo initialization skipped.")
        return False
    if existing and any(profile.source != "synthetic_demo" for profile in existing):
        raise RuntimeError("Refusing to overwrite non-demo creator data.")

    now = datetime.now(timezone.utc)
    profiles = _profiles(now)
    metrics = _content_metrics(profiles, now)
    store.save_creator_profiles(profiles)
    store.save_content_metrics(metrics)
    store.upsert_historical_library(
        profiles,
        source_file="scripts/bootstrap_demo_data.py",
        source_query="synthetic_demo",
    )
    write_json(store.processed / "creator_ranking.json", ScreeningEngine().rank(profiles))
    write_json(
        store.raw / "data_quality_summary.json",
        {
            "generated_at": now.isoformat(timespec="seconds"),
            "dataset_type": "synthetic_demo",
            "profile_count": len(profiles),
            "content_metric_count": len(metrics),
            "covered_creator_count": len(profiles),
            "coverage_ratio": 1.0,
            "missing_published_at_ratio": 0.0,
            "missing_views_ratio": 0.0,
            "missing_likes_ratio": 0.0,
            "low_confidence_count": 0,
            "warnings": ["Synthetic demo data. Do not use these rows for real outreach or budget decisions."],
        },
    )
    L2Pipeline(data_root=data_root).run()
    L3Pipeline(data_root=data_root).run()
    print(f"[demo] Created {len(profiles)} synthetic creators and {len(metrics)} evidence rows.")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Initialize the public workbench with synthetic demo data")
    parser.add_argument("--data-root", default=str(DEFAULT_DATA_ROOT))
    parser.add_argument("--force", action="store_true", help="Refresh only when existing rows are all synthetic demos")
    args = parser.parse_args()
    create_demo_data(Path(args.data_root), force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

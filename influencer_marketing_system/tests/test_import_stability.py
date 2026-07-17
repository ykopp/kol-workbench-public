import importlib


def test_core_modules_import_as_package_without_top_level_path_side_effects():
    modules = [
        "influencer_marketing_system.layer1_collection.pipeline",
        "influencer_marketing_system.layer1_collection.screening.filters",
        "influencer_marketing_system.layer1_collection.sources.base",
        "influencer_marketing_system.layer1_collection.sources.brand_kol",
        "influencer_marketing_system.layer1_collection.sources.competitor_kol",
        "influencer_marketing_system.layer1_collection.sources.discovery_quality",
        "influencer_marketing_system.layer1_collection.sources.industry_kol",
        "influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment",
        "influencer_marketing_system.layer1_collection.sources.instagram_session_enrichment",
        "influencer_marketing_system.layer1_collection.sources.instagram_source",
        "influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery",
        "influencer_marketing_system.layer1_collection.sources.reddit_source",
        "influencer_marketing_system.layer1_collection.sources.skill_kol_discovery",
        "influencer_marketing_system.layer1_collection.sources.tiktok_source",
        "influencer_marketing_system.layer1_collection.sources.youtube_source",
        "influencer_marketing_system.layer2_analysis.pipeline",
        "influencer_marketing_system.layer2_analysis.analyzers.audience_match",
        "influencer_marketing_system.layer2_analysis.analyzers.content_quality",
        "influencer_marketing_system.layer2_analysis.analyzers.content_spread",
        "influencer_marketing_system.layer2_analysis.analyzers.industry_trend",
        "influencer_marketing_system.layer3_outreach.pipeline",
        "influencer_marketing_system.layer3_outreach.recommendation.engine",
        "influencer_marketing_system.layer3_outreach.recommendation.scoring",
        "influencer_marketing_system.layer3_outreach.recommendation.similarity",
        "influencer_marketing_system.layer3_outreach.pool_manager.dedup",
        "influencer_marketing_system.layer3_outreach.pool_manager.recommendation_writer",
        "influencer_marketing_system.shared.exporter",
        "influencer_marketing_system.scripts.discover_kol_candidates",
        "influencer_marketing_system.scripts.import_content_metrics",
        "influencer_marketing_system.scripts.import_last30days_evidence",
        "influencer_marketing_system.scripts.instagram_login_session",
    ]

    for module_name in modules:
        importlib.import_module(module_name)

import csv
import sys
import time
from types import SimpleNamespace

import pytest

from influencer_marketing_system.layer1_collection.sources.brand_kol import BrandKOLDataSource
from influencer_marketing_system.layer1_collection.sources.account_classifier import classify_account
from influencer_marketing_system.layer1_collection.sources.discovery_quality import summarize_profiles
from influencer_marketing_system.layer1_collection.sources.firecrawl_kol_discovery import FirecrawlKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.instagram_free_enrichment import (
    InstagramFreeEnrichmentSource,
    parse_instagram_public_metadata,
)
from influencer_marketing_system.layer1_collection.sources.instagram_session_enrichment import InstagramSessionEnrichmentSource
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import LiveWebKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import build_instagram_search_queries
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import build_social_search_queries
from influencer_marketing_system.layer1_collection.sources.live_web_kol_discovery import build_tiktok_search_queries
from influencer_marketing_system.layer1_collection.sources.skill_kol_discovery import SkillKOLDiscoverySource
from influencer_marketing_system.layer1_collection.sources.tiktok_source import TikTokDataSource
from influencer_marketing_system.scripts.discover_kol_candidates import main as discovery_cli_main
from influencer_marketing_system.scripts.discover_kol_candidates import load_search_result_rows
from influencer_marketing_system.shared.models import CreatorProfile


def test_account_classifier_distinguishes_ibd_media_and_individual_creator():
    ibd = classify_account(
        name="Downtown Bicycle Shop",
        handle="downtownbicycleshop",
        evidence_text="Local bike shop and authorized dealer. Bicycle sales and service with store hours.",
    )
    media = classify_account(
        name="BikeRadar",
        handle="bikeradar",
        evidence_text="Cycling news and helmet review from the editorial team.",
    )
    creator = classify_account(
        name="Arleigh Greenwald / BikeShopGirl",
        handle="bikeshopgirl",
        evidence_text="Independent cycling creator and product reviewer sharing my review.",
    )

    assert (ibd.account_type, ibd.kol_eligibility) == ("ibd_retailer", "excluded")
    assert (media.account_type, media.kol_eligibility) == ("media_publisher", "excluded")
    assert (creator.account_type, creator.kol_eligibility) == ("creator", "eligible")


def test_account_classifier_requires_commerce_evidence_for_bike_shop_metaphor():
    retailer = classify_account(
        name="Jenson USA",
        handle="jensonusabicycles",
        evidence_text=(
            "America's Bike Shop with the largest selection. We carry bikes and accessories. "
            "Call or text our Gear Advisor."
        ),
    )
    person_led = classify_account(
        name="Spin with Jim",
        handle="spinwithjim",
        evidence_text=(
            "Join Jim for honest reviews. Think of us as your friendly neighbourhood bike shop, "
            "but with a side of humour."
        ),
    )

    assert (retailer.account_type, retailer.kol_eligibility) == ("ibd_retailer", "excluded")
    assert (person_led.account_type, person_led.kol_eligibility) == ("creator", "eligible")


def test_account_classifier_excludes_shop_style_business_name():
    business = classify_account(
        name="The Riding Family Shop",
        handle="the_riding_family",
        evidence_text=(
            "566 Followers, 1,337 Following, 144 Posts - See Instagram photos and "
            "videos from The Riding Family Shop (@the_riding_family)"
        ),
    )

    assert (business.account_type, business.kol_eligibility) == ("brand", "excluded")


def test_account_classifier_accepts_person_name_but_not_topic_business_name():
    person = classify_account(
        name="Arleigh Greenwald",
        handle="hiarleigh",
        evidence_text="Instagram photos and videos about family biking.",
        allow_person_name=True,
    )
    business = classify_account(
        name="TST Wheels",
        handle="tstebike",
        evidence_text="Instagram photos and videos about family biking.",
    )

    assert (person.account_type, person.kol_eligibility) == ("creator", "eligible")
    assert business.account_type != "creator"


def test_account_classifier_does_not_treat_creator_program_as_a_person():
    brand_program = classify_account(
        name="TARRAN",
        handle="tarranbikes",
        evidence_text="Join the TARRAN Creator Program and create product videos.",
    )
    product_account = classify_account(
        name="Lumos Helmet",
        handle="lumos",
        evidence_text="Instagram photos and videos from Lumos Helmet.",
    )

    assert (brand_program.account_type, brand_program.kol_eligibility) == ("brand", "excluded")
    assert (product_account.account_type, product_account.kol_eligibility) == ("brand", "excluded")


def test_account_classifier_accepts_motorbike_creator_display_name():
    creator = classify_account(
        name="Vishu Roy | Cycling/Motorbikes Creator",
        handle="cycleriderroy",
        evidence_text="Instagram photos and videos from Vishu Roy.",
        allow_person_name=True,
    )

    assert (creator.account_type, creator.kol_eligibility) == ("creator", "eligible")


def test_skill_discovery_extracts_instagram_handles_and_excludes_official_accounts(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    (kol_pr / "account_map.csv").write_text(
        "brand,platform,account_url,account_handle,is_official\n"
        "Lumos,instagram,https://www.instagram.com/lumoshelmet,lumoshelmet,yes\n",
        encoding="utf-8",
    )
    (kol_pr / "search_hits.csv").write_text(
        "brand,query,query_type,platform,title,snippet,url\n"
        "Lumos,site:instagram.com bike helmet,kol_candidate,instagram,"
        "Urban cycling review by @cityrider,"
        "Full helmet commute post by @cityrider,"
        "https://news.google.com/rss/articles/example\n"
        "Lumos,site:instagram.com bike helmet,kol_candidate,instagram,"
        "Official update by @lumoshelmet,"
        "Official brand account,"
        "https://news.google.com/rss/articles/official\n",
        encoding="utf-8",
    )

    profiles = SkillKOLDiscoverySource(kol_pr_dir=kol_pr).discover_profiles(platform="instagram")

    assert [p.handle for p in profiles] == ["cityrider"]
    assert profiles[0].profile_url == "https://www.instagram.com/cityrider/"
    assert profiles[0].source == "skill_kol_discovery:search_hits.csv"


def test_skill_discovery_excludes_obvious_official_and_store_handles(tmp_path):
    source = SkillKOLDiscoverySource(kol_pr_dir=tmp_path)
    profiles = LiveWebKOLDiscoverySource(evidence_parser=source).discover_profiles_from_results(
        [
            {
                "title": "Helmet review by @real_city_rider",
                "snippet": "Urban cycling creator",
                "url": "https://www.instagram.com/real_city_rider/",
                "query": "helmet review",
            },
            {
                "title": "Official helmet page",
                "snippet": "Helmet review",
                "url": "https://www.instagram.com/examplehelmets_official/",
                "query": "helmet review",
            },
            {
                "title": "Moto store",
                "snippet": "Helmet review",
                "url": "https://www.instagram.com/reisemotostore_bengaluru/",
                "query": "helmet review",
            },
        ],
        platform="instagram",
        relevance_terms=["helmet review"],
    )

    assert [profile.handle for profile in profiles] == ["real_city_rider"]


def test_brand_master_expands_combined_youtube_instagram_platforms(tmp_path):
    path = tmp_path / "master.tsv"
    path.write_text(
        "Creator\tPlatform\tFollowers\tAvgViews\tエンゲージメント率\n"
        "Two Platform Creator\tYT+IG\t18K\t2K\t4.2%\n",
        encoding="utf-8",
    )

    profiles = BrandKOLDataSource()._parse_master_v2(path)

    assert {p.platform for p in profiles} == {"youtube", "instagram"}
    assert {p.creator_id for p in profiles} == {
        "youtube_two_platform_creator",
        "instagram_two_platform_creator",
    }


def test_brand_integrated_metrics_skips_not_found_and_canonicalizes_stale_handles(tmp_path):
    path = tmp_path / "integrated.tsv"
    path.write_text(
        "创作者名称\tProfile URL\t平台\t粉丝量/订阅量\t平均播放量\t视频/内容类型\t风险标记\t验证状态\t市场\n"
        "Arleigh Greenwald / BikeShopGirl\thttps://www.youtube.com/@arleighgreenwald\tYouTube\t25.5K\t4.2K\tReview\t已有合作\tVerified\tNorth America\n"
        "The Cycling Scot\thttps://www.youtube.com/@TheCyclingScot\tYouTube\tUnknown\tUnknown\t\tProfile/Sample URL 动态验证 404\tNot Found\tUK / Europe\n",
        encoding="utf-8",
    )

    profiles = BrandKOLDataSource()._parse_integrated_metrics(path)

    assert [p.name for p in profiles] == ["Arleigh Greenwald / BikeShopGirl"]
    assert profiles[0].profile_url == "https://www.youtube.com/channel/UCoga_NxydHxLWszipSWfJsA"


def test_brand_shortlist_skips_not_found_records(tmp_path):
    path = tmp_path / "shortlist.tsv"
    path.write_text(
        "账号/创作者名称\t优先级\t类型\t平台\t市场\tProfile URL\tSample URL\t来源池\t公开数据/表现\tWhy Lumos Fit\t建议合作\t触达路径\t风险标记\t验证状态\n"
        "The Cycling Scot\tReserve\tKOL\tYouTube\tUK / Europe\thttps://www.youtube.com/@TheCyclingScot\thttps://www.youtube.com/@TheCyclingScot\tCompetitor\t\t\t暂停触达\tUnknown\tProfile/Sample URL 动态验证 404\tNot Found\n"
        "Valid Creator\tP1\tKOL\tYouTube\tNorth America\thttps://www.youtube.com/@validcreator\t\tManual\t\t\tReview\tEmail\t\tVerified\n",
        encoding="utf-8",
    )

    profiles = BrandKOLDataSource()._parse_shortlist(path)

    assert [p.name for p in profiles] == ["Valid Creator"]


def test_live_web_discovery_parses_public_search_results_and_reuses_filters(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    (kol_pr / "account_map.csv").write_text(
        "brand,platform,account_url,account_handle,is_official\n"
        "Lumos,instagram,https://www.instagram.com/lumoshelmet,lumoshelmet,yes\n",
        encoding="utf-8",
    )
    html = """
    <div class="result">
      <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.instagram.com%2Fcityrider%2F">City rider</a>
      <a class="result__snippet">Bike commute helmet review and urban cycling posts.</a>
    </div>
    <div class="result">
      <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.instagram.com%2Flumoshelmet%2F">Lumos</a>
      <a class="result__snippet">Official brand account.</a>
    </div>
    """

    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    source = LiveWebKOLDiscoverySource(fetcher=lambda query: html, evidence_parser=parser)
    profiles = source.discover_profiles(queries=["site:instagram.com bike helmet"], max_results=10)

    assert [p.handle for p in profiles] == ["cityrider"]
    assert profiles[0].source == "live_web_search"
    assert profiles[0].market == "Global"
    assert source.last_query_diagnostics == [
        {
            "index": 1,
            "query": "site:instagram.com bike helmet",
                "search_result_count": 2,
                "candidate_key_count": 1,
                "status": "ok",
        }
    ]


def test_live_web_discovery_parses_bing_result_blocks(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    html = """
    <li class="b_algo">
      <h2><a href="https://www.instagram.com/gravelcreator/">Gravel Creator on Instagram</a></h2>
      <div class="b_caption"><p>Helmet review, gravel bike and cycling safety posts.</p></div>
    </li>
    """

    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    source = LiveWebKOLDiscoverySource(fetcher=lambda query: html, evidence_parser=parser)
    profiles = source.discover_profiles(queries=["site:instagram.com gravel helmet"], max_results=10)

    assert [p.handle for p in profiles] == ["gravelcreator"]
    assert profiles[0].profile_url == "https://www.instagram.com/gravelcreator/"


def test_live_web_discovery_imports_search_result_rows(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    source = LiveWebKOLDiscoverySource(evidence_parser=parser)

    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "North America bike commuter",
                "snippet": "Urban cyclist creator",
                "url": "https://www.instagram.com/citycommuterdaily/",
                "query": 'site:instagram.com "bike commuter"',
            }
        ],
        platform="instagram",
        market="North America",
    )

    assert [p.handle for p in profiles] == ["citycommuterdaily"]
    assert profiles[0].source == "search_results_file"
    assert profiles[0].market == "North America / Needs Review"


def test_live_web_discovery_filters_results_by_page_evidence_not_query_text(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    source = LiveWebKOLDiscoverySource(evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=kol_pr))

    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "Generic lifestyle post",
                "snippet": "Daily routine and wellness content.",
                "url": "https://www.tiktok.com/@unrelated/video/1001",
                "query": "urban cycling creator",
            },
            {
                "title": "Bike workout routine",
                "snippet": "Indoor fitness training.",
                "url": "https://www.tiktok.com/@partialmatch/video/1003",
                "query": "bike commuter creator",
            },
            {
                "title": "Urban cycling commute review",
                "snippet": "Bike safety and helmet test in Toronto.",
                "url": "https://www.tiktok.com/@cityrider/video/1002",
                "query": "urban cycling creator",
            },
        ],
        platform="tiktok",
        market="North America",
        relevance_terms=["urban cycling", "helmet review"],
    )

    assert [profile.handle for profile in profiles] == ["cityrider"]
    assert profiles[0].market == "North America"


def test_live_web_relevance_does_not_use_profile_url_tokens(tmp_path):
    source = LiveWebKOLDiscoverySource(
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path)
    )

    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "Weekend updates",
                "snippet": "Photos, stories and daily life.",
                "url": "https://www.instagram.com/familyriding/",
            }
        ],
        platform="instagram",
        relevance_terms=["family riding"],
    )

    assert profiles == []


def test_live_web_target_market_remains_needs_review_without_page_evidence(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    source = LiveWebKOLDiscoverySource(evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=kol_pr))

    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "Urban cycling commute review",
                "snippet": "Bike safety and helmet test.",
                "url": "https://www.tiktok.com/@cityrider/video/1002",
                "query": "North America urban cycling creator",
            }
        ],
        platform="tiktok",
        market="North America",
        relevance_terms=["urban cycling"],
    )

    assert profiles[0].market == "North America / Needs Review"


def test_social_profile_only_market_stays_needs_review_even_when_serp_mentions_region(tmp_path):
    source = LiveWebKOLDiscoverySource(
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path)
    )
    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "Shannon Johnson family biking in North America",
                "snippet": "United States family cycling profile.",
                "url": "https://www.instagram.com/johnsonfamilybiking/",
            }
        ],
        platform="instagram",
        market="United States",
        relevance_terms=["family biking"],
    )

    assert profiles[0].market == "United States / Needs Review"

    canada_profiles = source.discover_profiles_from_results(
        [
            {
                "title": "Urban cycling commute review",
                "snippet": "Bike safety and helmet test.",
                "url": "https://www.tiktok.com/@cityrider/video/1002",
                "query": "Canada urban cycling creator",
            }
        ],
        platform="tiktok",
        market="Canada",
        relevance_terms=["urban cycling"],
    )
    assert canada_profiles[0].market == "Canada / Needs Review"


def test_firecrawl_discovery_parses_search_payload_without_sdk(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    source = FirecrawlKOLDiscoverySource(api_key="test-key", evidence_parser=parser)

    def fake_search(query, limit=10, platform="instagram"):
        return source._normalize_results(
            {
                "data": [
                    {
                        "url": "https://www.instagram.com/cityrider/",
                        "title": "City Rider on Instagram",
                        "description": "North America bike commuter and helmet review creator",
                        "markdown": "Urban cycling creator posting gear reviews.",
                    }
                ]
            },
            platform=platform,
        )

    source._search_firecrawl = fake_search

    profiles = source.discover_profiles(
        platform="instagram",
        market="North America",
        queries=["site:instagram.com bike commuter"],
        max_results=10,
    )

    assert [p.handle for p in profiles] == ["cityrider"]
    assert profiles[0].source == "firecrawl_search"
    assert profiles[0].confidence == 0.66
    assert source.last_summary["status"] == "ok"
    assert source.last_query_diagnostics[0]["source"] == "firecrawl_kol_discovery"
    assert source.last_query_diagnostics[0]["candidate_key_count"] == 1


def test_firecrawl_discovery_skips_when_unconfigured(monkeypatch):
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.delenv("FIRECRAWL_API_URL", raising=False)
    source = FirecrawlKOLDiscoverySource(api_key="", api_url="https://api.firecrawl.dev")

    profiles = source.discover_profiles(queries=["site:instagram.com helmet"], max_results=10)

    assert profiles == []
    assert source.last_summary["status"] == "skipped"
    assert source.last_summary["configured"] is False
    assert "Firecrawl skipped" in source.last_summary["warnings"][0]


def test_firecrawl_rejects_domain_mentions_outside_platform_url():
    source = FirecrawlKOLDiscoverySource(api_key="test-key")

    rows = source._normalize_results(
        {
            "data": [
                {
                    "url": "https://example.com/directory/city-rider",
                    "title": "Instagram creator directory",
                    "description": "Find city riders on instagram.com",
                }
            ]
        },
        platform="instagram",
    )

    assert rows == []


def test_live_web_captcha_page_is_error_not_no_results(tmp_path):
    source = LiveWebKOLDiscoverySource(
        fetcher=lambda query: "<html><body>Verify you are human CAPTCHA</body></html>",
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path),
        use_ddgs=False,
    )

    assert source.discover_profiles(
        platform="instagram",
        queries=["site:instagram.com helmet creator"],
    ) == []
    assert source.last_query_diagnostics[0]["status"] == "error"
    assert source.last_query_diagnostics[0]["error_code"] == "captcha"


def test_discovery_cli_writes_diagnostics_for_search_result_file(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    search_file = tmp_path / "search_results.csv"
    search_file.write_text(
        "title,snippet,url,query\n"
        "North America bike commuter,Urban cyclist creator,https://www.instagram.com/citycommuterdaily/,site:instagram.com bike commuter\n",
        encoding="utf-8",
    )
    data_root = tmp_path / "data"

    assert discovery_cli_main(
        [
            "--platform",
            "instagram",
            "--market",
            "North America",
            "--max-results",
            "20",
            "--data-root",
            str(data_root),
            "--kol-pr-dir",
            str(kol_pr),
            "--search-results-file",
            str(search_file),
        ]
    ) == 0

    diagnostics = __import__("json").loads(
        (data_root / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8")
    )
    quality = __import__("json").loads(
        (data_root / "raw" / "instagram_discovery_quality_summary.json").read_text(encoding="utf-8")
    )
    with (data_root / "raw" / "instagram_discovery_candidate_examples.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        example_rows = list(csv.DictReader(f))
    with (data_root / "raw" / "instagram_discovery_search_queries.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        query_rows = list(csv.DictReader(f))
    with (data_root / "raw" / "instagram_discovery_query_diagnostics.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        query_diagnostic_rows = list(csv.DictReader(f))

    assert diagnostics["search_results_files"][0]["row_count"] == 1
    assert diagnostics["source_attempts"][f"search_results_file:{search_file.name}"]["candidate_count"] == 1
    assert diagnostics["candidate_examples"][0]["handle"] == "citycommuterdaily"
    assert quality["diagnostics"]["search_results_files"][0]["path"] == str(search_file)
    assert example_rows[0]["handle"] == "citycommuterdaily"
    assert example_rows[0]["source"] == f"search_results_file:{search_file.name}"
    assert query_rows == []
    assert query_diagnostic_rows == []


def test_discovery_cli_records_skipped_firecrawl_when_unconfigured(tmp_path, monkeypatch):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    data_root = tmp_path / "data"
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    monkeypatch.delenv("FIRECRAWL_API_URL", raising=False)

    assert discovery_cli_main(
        [
            "--platform",
            "instagram",
            "--market",
            "North America",
            "--max-results",
            "5",
            "--data-root",
            str(data_root),
            "--kol-pr-dir",
            str(kol_pr),
            "--firecrawl",
            "--query",
            "site:instagram.com bike commuter",
        ]
    ) == 0

    diagnostics = __import__("json").loads(
        (data_root / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8")
    )

    attempt = diagnostics["source_attempts"]["firecrawl_kol_discovery"]
    assert attempt["status"] == "skipped"
    assert attempt["candidate_count"] == 0
    assert diagnostics["warnings"]
    assert diagnostics["search_queries"][0]["source"] == "firecrawl_kol_discovery"


def test_search_results_loader_rejects_missing_required_columns(tmp_path):
    search_file = tmp_path / "bad_search_results.csv"
    search_file.write_text(
        "title,url\n"
        "North America bike commuter,https://www.instagram.com/citycommuterdaily/\n",
        encoding="utf-8",
    )

    try:
        load_search_result_rows(search_file)
    except ValueError as exc:
        assert "missing required columns" in str(exc)
        assert "snippet" in str(exc)
        assert "query" in str(exc)
    else:
        raise AssertionError("Expected missing-column validation error")


def test_discovery_cli_writes_per_query_live_web_diagnostics(tmp_path, monkeypatch):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    data_root = tmp_path / "data"

    def fake_search(self, query, max_results=10, platform="instagram"):
        if "bike commuter" in query:
            return [
                {
                    "title": "City Rider",
                    "snippet": "Urban cycling and helmet creator",
                    "url": "https://www.instagram.com/cityrider/",
                }
            ]
        return []

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "_search_with_ddgs", fake_search)
    monkeypatch.setattr(LiveWebKOLDiscoverySource, "_fetch_search_html", lambda self, query: "")

    assert discovery_cli_main(
        [
            "--platform",
            "instagram",
            "--market",
            "North America",
            "--max-results",
            "10",
            "--data-root",
            str(data_root),
            "--kol-pr-dir",
            str(kol_pr),
            "--live-web",
            "--query",
            'site:instagram.com "bike commuter"',
            "--query",
            'site:instagram.com "helmet"',
        ]
    ) == 0

    diagnostics = __import__("json").loads(
        (data_root / "raw" / "instagram_discovery_diagnostics.json").read_text(encoding="utf-8")
    )

    assert diagnostics["source_attempts"]["live_web_kol_discovery"]["queries_with_candidates"] == 1
    assert diagnostics["query_diagnostics"] == [
        {
            "index": 1,
            "query": 'site:instagram.com "bike commuter"',
            "search_result_count": 1,
            "candidate_key_count": 1,
            "status": "ok",
        },
        {
            "index": 2,
            "query": 'site:instagram.com "helmet"',
            "search_result_count": 0,
            "candidate_key_count": 0,
            "status": "no_results",
        },
    ]
    with (data_root / "raw" / "instagram_discovery_query_diagnostics.csv").open(
        "r",
        encoding="utf-8",
        newline="",
    ) as f:
        rows = list(csv.DictReader(f))
    assert rows[0]["query"] == 'site:instagram.com "bike commuter"'
    assert rows[0]["candidate_key_count"] == "1"
    assert rows[1]["candidate_key_count"] == "0"


def test_instagram_query_builder_covers_category_scene_competitor_and_market():
    queries = build_instagram_search_queries(market="North America", max_queries=50)

    assert any('"bike commuter"' in q for q in queries)
    assert any("site:instagram.com/reel" in q and "car free commute" in q for q in queries)
    assert any('"Lumos helmet"' in q for q in queries)
    assert any('"USA"' in q or '"Canada"' in q for q in queries)


def test_social_query_builder_allows_optional_query_pools_to_be_disabled():
    queries = build_social_search_queries(
        platform="instagram",
        market="North America",
        category_terms=["cargo bike"],
        scene_terms=[],
        competitor_terms=[],
        max_queries=50,
    )

    assert len(queries) == 3
    assert all("cargo bike" in query for query in queries)
    assert not any("Lumos helmet" in query for query in queries)


def test_tiktok_query_builder_targets_public_creator_pages():
    queries = build_tiktok_search_queries(market="North America", max_queries=50)

    assert any('site:tiktok.com "bike commuter"' in query for query in queries)
    assert any("site:tiktok.com/@" in query and "car free commute" in query for query in queries)
    assert any('"USA"' in query or '"Canada"' in query for query in queries)


def test_live_web_discovery_extracts_tiktok_handle_and_canonical_profile(tmp_path):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    html = """
    <li class="b_algo">
      <h2><a href="https://www.tiktok.com/@cityride/video/1234567890">City Ride on TikTok</a></h2>
      <div class="b_caption"><p>North America commuter cycling and helmet review.</p></div>
    </li>
    <li class="b_algo">
      <h2><a href="https://www.instagram.com/not_tiktok/">Wrong platform</a></h2>
    </li>
    """
    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    source = LiveWebKOLDiscoverySource(fetcher=lambda query: html, evidence_parser=parser)

    profiles = source.discover_profiles(
        platform="tiktok",
        market="North America",
        queries=['site:tiktok.com/@ "bike commuter"'],
        max_results=10,
    )

    assert [profile.handle for profile in profiles] == ["cityride"]
    assert profiles[0].profile_url == "https://www.tiktok.com/@cityride"
    assert profiles[0].market == "North America"


def test_live_web_discovery_uses_market_query_builder_by_default(tmp_path, monkeypatch):
    kol_pr = tmp_path / "KOL_PR"
    kol_pr.mkdir()
    parser = SkillKOLDiscoverySource(kol_pr_dir=kol_pr)
    seen_queries = []

    def fake_search(self, query, max_results=10, platform="instagram"):
        seen_queries.append(query)
        return []

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "_search_with_ddgs", fake_search)
    source = LiveWebKOLDiscoverySource(fetcher=lambda _query: "", evidence_parser=parser)
    source.use_ddgs = True

    source.discover_profiles(market="North America", max_results=1)

    assert seen_queries
    assert any('"USA"' in query or '"Canada"' in query for query in seen_queries)


def test_free_enrichment_gracefully_skips_when_dependency_missing(monkeypatch):
    original_import = __import__

    def fake_import(name, *args, **kwargs):
        if name == "instaloader":
            raise ImportError("missing for test")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", fake_import)
    profile = CreatorProfile(
        creator_id="instagram_cityrider",
        name="@cityrider",
        handle="cityrider",
        platform="instagram",
        profile_url="https://www.instagram.com/cityrider/",
        confidence=0.55,
    )

    enriched = InstagramFreeEnrichmentSource().enrich_profiles([profile])

    assert enriched[0].followers is None
    assert "enrichment skipped" in enriched[0].bio


def test_instagram_public_metadata_parses_open_graph_counts():
    page_html = (
        '<html><head><meta property="og:description" '
        'content="47K Followers, 1,932 Following, 3,556 Posts - '
        'See Instagram photos and videos from The Velographer (@the.velographer)" />'
        "</head></html>"
    )

    metadata = parse_instagram_public_metadata(page_html)

    assert metadata["followers"] == 47_000
    assert metadata["following"] == 1_932
    assert metadata["total_posts"] == 3_556
    assert metadata["display_name"] == "The Velographer"
    assert metadata["handle"] == "the.velographer"


def test_instagram_public_enrichment_rejects_mismatched_returned_handle():
    page_html = (
        '<meta property="og:description" content="987K Followers, 12 Following, '
        '50 Posts - See Instagram photos and videos from Wrong Account (@wrong)" />'
    )
    profile = CreatorProfile(
        creator_id="instagram_expected",
        name="@expected",
        handle="expected",
        platform="instagram",
        profile_url="https://www.instagram.com/expected/",
    )
    enricher = InstagramFreeEnrichmentSource(public_fetcher=lambda url: page_html)

    enriched = enricher.enrich_profiles_public([profile])

    assert enriched[0].followers is None
    assert enriched[0].name == "@expected"
    assert enricher.last_summary["enriched"] == 0
    assert enricher.last_summary["errors"] == [
        "@expected: public metadata handle mismatch (@wrong)"
    ]


def test_imported_results_require_requested_platform_domain(tmp_path):
    source = LiveWebKOLDiscoverySource(
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path / "KOL_PR")
    )

    profiles = source.discover_profiles_from_results(
        [
            {
                "title": "@inventedcreator smart bike helmet review",
                "snippet": "Instagram cycling creator",
                "url": "https://example.com/not-social",
            }
        ],
        platform="instagram",
        relevance_terms=["smart bike helmet"],
    )

    assert profiles == []
    assert source.last_evidence_links == {}


def test_ddgs_results_require_platform_domain_in_url(tmp_path, monkeypatch):
    class FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def text(self, query, max_results):
            return [
                {
                    "href": "https://example.com/not-social",
                    "title": "Instagram @inventedcreator",
                    "body": "instagram.com smart bike helmet creator",
                },
                {
                    "href": "https://www.instagram.com/actualcreator/",
                    "title": "Actual creator",
                    "body": "smart bike helmet creator",
                },
            ]

    monkeypatch.setitem(sys.modules, "ddgs", SimpleNamespace(DDGS=FakeDDGS))
    source = LiveWebKOLDiscoverySource(
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path / "KOL_PR")
    )

    rows = source._search_with_ddgs("smart bike helmet", platform="instagram")

    assert rows == [
        {
            "url": "https://www.instagram.com/actualcreator/",
            "title": "Actual creator",
            "snippet": "smart bike helmet creator",
        }
    ]


def test_live_web_search_stops_between_queries_when_time_budget_is_exhausted(tmp_path):
    html = """
    <div class="result">
      <a class="result__a" href="https://www.instagram.com/boundedcreator/">Bounded creator</a>
      <a class="result__snippet">Independent urban cycling creator and helmet reviewer.</a>
    </div>
    """
    calls = []

    def slow_fetch(query):
        calls.append(query)
        time.sleep(0.12)
        return html

    source = LiveWebKOLDiscoverySource(
        fetcher=slow_fetch,
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path / "KOL_PR"),
    )
    profiles = source.discover_profiles(
        platform="instagram",
        market="Global",
        queries=["urban cycling", "helmet review", "bike safety"],
        max_results=10,
        time_budget_sec=0.1,
    )

    assert len(calls) == 1
    assert len(profiles) == 1
    assert source.last_budget_exhausted is True
    assert source.last_query_diagnostics[-1]["status"] == "error"
    assert "time budget exceeded" in source.last_query_diagnostics[-1]["error"].lower()


def test_live_web_search_finishes_queries_without_background_workers(tmp_path):
    calls = []

    def bounded_fetch(query):
        calls.append(query)
        handle = "firstcreator" if "first" in query else "secondcreator"
        return f"""
        <div class="result">
          <a class="result__a" href="https://www.instagram.com/{handle}/">{handle}</a>
          <a class="result__snippet">Independent urban cycling creator.</a>
        </div>
        """

    source = LiveWebKOLDiscoverySource(
        fetcher=bounded_fetch,
        evidence_parser=SkillKOLDiscoverySource(kol_pr_dir=tmp_path / "KOL_PR"),
        use_ddgs=False,
    )
    progress_events = []
    profiles = source.discover_profiles(
        platform="instagram",
        market="Global",
        queries=["first urban cycling", "second urban cycling"],
        max_results=10,
        time_budget_sec=5,
        parallel_queries=2,
        progress_callback=progress_events.append,
    )

    assert set(calls) == {"first urban cycling", "second urban cycling"}
    assert {profile.handle for profile in profiles} == {"firstcreator", "secondcreator"}
    assert [row["index"] for row in source.last_query_diagnostics] == [1, 2]
    assert [event["index"] for event in progress_events] == [1, 2]


def test_tiktok_direct_search_routes_through_public_web(monkeypatch):
    seen = {}

    def fake_discover(self, **kwargs):
        seen.update(kwargs)
        self.last_query_diagnostics = [{"status": "ok", "query": kwargs["queries"][0]}]
        return [
            CreatorProfile(
                creator_id="tiktok_actualcreator",
                name="Actual Creator",
                handle="actualcreator",
                platform="tiktok",
                profile_url="https://www.tiktok.com/@actualcreator",
            )
        ]

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", fake_discover)

    source = TikTokDataSource()
    rows = source.search("bike helmet review", max_results=2)

    assert rows[0]["profile_url"] == "https://www.tiktok.com/@actualcreator"
    assert all(query.startswith("site:tiktok.com") for query in seen["queries"])
    assert source.last_search_diagnostics[0]["status"] == "ok"


def test_tiktok_direct_search_surfaces_public_web_failure(monkeypatch):
    def fake_discover(self, **kwargs):
        self.last_query_diagnostics = [{"status": "error", "error": "network blocked"}]
        return []

    monkeypatch.setattr(LiveWebKOLDiscoverySource, "discover_profiles", fake_discover)

    with pytest.raises(RuntimeError, match="network blocked"):
        TikTokDataSource().search("bike helmet review", max_results=2)


def test_instagram_public_enrichment_adds_metrics_without_login_or_api():
    page_html = (
        '<meta property="og:description" content="16K Followers, 5,964 Following, '
        '3,273 Posts - See Instagram photos and videos from Michael Calvino || '
        'Cycling Creator (@michaelcalvino86)" />'
    )
    profile = CreatorProfile(
        creator_id="instagram_michaelcalvino86",
        name="@michaelcalvino86",
        handle="michaelcalvino86",
        platform="instagram",
        profile_url="https://www.instagram.com/michaelcalvino86/",
        confidence=0.62,
        source="live_web_search",
    )
    enricher = InstagramFreeEnrichmentSource(
        max_profiles=1,
        public_fetcher=lambda url: page_html,
    )

    enriched = enricher.enrich_profiles_public([profile])

    assert enriched[0].followers == 16_000
    assert enriched[0].total_posts == 3_273
    assert enriched[0].name == "Michael Calvino || Cycling Creator"
    assert enriched[0].account_type == "creator"
    assert enriched[0].kol_eligibility == "eligible"
    assert enriched[0].source.endswith("+instagram_public_meta")
    assert enricher.last_summary["followers_enriched"] == 1


def test_instagram_public_enrichment_reclassifies_bike_store_as_ibd():
    page_html = (
        '<meta property="og:description" content="12K Followers, 900 Following, '
        '2,000 Posts - See Instagram photos and videos from BICI | CANADA’S BIKE STORE '
        '(@bicicletta.cc)" />'
    )
    profile = CreatorProfile(
        creator_id="instagram_bicicletta_cc",
        name="@bicicletta.cc",
        handle="bicicletta.cc",
        platform="instagram",
        profile_url="https://www.instagram.com/bicicletta.cc/",
        account_type="unknown",
        kol_eligibility="needs_review",
    )
    enricher = InstagramFreeEnrichmentSource(public_fetcher=lambda url: page_html)

    enriched = enricher.enrich_profiles_public([profile])

    assert enriched[0].account_type == "ibd_retailer"
    assert enriched[0].kol_eligibility == "excluded"


def test_discovery_quality_summary_flags_missing_data():
    profiles = [
        CreatorProfile(
            creator_id="ig_1",
            name="@cityrider",
            handle="cityrider",
            platform="instagram",
            profile_url="https://www.instagram.com/cityrider/",
            confidence=0.55,
            source="live_web_search",
            market="North America / Needs Review",
        ),
        CreatorProfile(
            creator_id="yt_1",
            name="YT",
            platform="youtube",
            followers=1000,
        ),
    ]

    summary = summarize_profiles(
        profiles,
        platform="instagram",
        diagnostics={"warnings": ["instagram playwright session login state missing"]},
    )

    assert summary["candidate_count"] == 1
    assert summary["missing_followers_count"] == 1
    assert summary["needs_review_count"] == 1
    assert summary["source_breakdown"] == {"live_web_search": 1}
    assert summary["diagnostics"]["warnings"] == ["instagram playwright session login state missing"]


def test_session_enrichment_skips_without_login_state(tmp_path):
    profile = CreatorProfile(
        creator_id="instagram_cityrider",
        name="@cityrider",
        handle="cityrider",
        platform="instagram",
        profile_url="https://www.instagram.com/cityrider/",
        confidence=0.55,
    )

    enricher = InstagramSessionEnrichmentSource(user_data_dir=tmp_path / "missing_profile")
    enriched = enricher.enrich_profiles([profile])

    assert enriched[0].followers is None
    assert "login state missing" in enriched[0].bio
    assert enricher.last_summary["session_available"] is False
    assert enricher.last_summary["attempted"] == 0

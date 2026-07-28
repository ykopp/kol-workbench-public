from pathlib import Path

from streamlit.testing.v1 import AppTest

from influencer_marketing_system import app


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def test_workflow_navigation_groups_cover_every_existing_page():
    routed_pages = set(app._WORKFLOW_PAGE_TO_LEGACY.values())

    assert tuple(app._WORKFLOW_PAGES) == (
        "Find & review",
        "Analysis & recommendations",
        "PR & competitor monitor",
        "Data & advanced",
    )
    assert routed_pages == set(app._LEGACY_PAGE_OPTIONS)

    at = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
    assert not at.exception
    assert at.sidebar.radio[1].label == "Workflow"
    assert at.sidebar.radio[1].options == list(app._WORKFLOW_PAGES)
    assert at.segmented_control[0].label == "View"
    assert at.segmented_control[0].options == ["Find KOLs", "Evidence review", "Creator library"]


def test_workflow_navigation_opens_analysis_subnavigation():
    at = AppTest.from_file(str(APP_PATH), default_timeout=20).run()

    at.sidebar.radio[1].set_value("Analysis & recommendations")
    at.run()

    assert not at.exception
    view = next(widget for widget in at.segmented_control if widget.label == "View")
    assert view.options == [
        "Overview",
        "Recommendations",
        "Similar creators",
        "L2 evidence analysis",
        "L3 shortlist",
    ]


def test_similar_creator_page_exposes_link_quality_pool_and_existing_pool_modes():
    at = AppTest.from_file(str(APP_PATH), default_timeout=20).run()
    at.sidebar.radio[1].set_value("Analysis & recommendations")
    at.run()
    view = next(widget for widget in at.segmented_control if widget.label == "View")
    view.set_value("Similar creators")
    at.run()

    assert not at.exception
    mode = next(widget for widget in at.segmented_control if widget.label == "Discovery mode")
    assert mode.options == ["KOL link", "Quality pool", "Compare current pool"]
    assert mode.value == "KOL link"
    assert {widget.label for widget in at.text_input} >= {
        "KOL profile link",
        "What should be similar",
    }
    assert any(button.label == "Find similar KOLs" for button in at.button)


def test_evidence_only_empty_results_explain_active_constraints():
    at = AppTest.from_file(str(APP_PATH), default_timeout=20)
    at.session_state["team_quick_search_result"] = {
        "rows": [],
        "excluded_rows": [],
        "source_mode": "offline_simulation",
        "from_cache": False,
        "queries": ["site:youtube.com cycling reviewer"],
        "warnings": ["Evidence-only targeting removed candidates with unknown target fields"],
        "targeting": {
            "mode": "evidence_only",
            "creator_types": ["reviewer"],
            "creator_age_band": "25-34",
            "audience_age_band": "",
            "audience_focus": "",
            "audience_interests": "urban cycling",
            "content_language": "english",
            "follower_min": 10_000,
            "follower_max": 500_000,
        },
    }
    at.run()

    assert not at.exception
    assert any("Evidence-only returned no candidates" in warning.value for warning in at.warning)
    assert any(
        "Creator type: reviewer" in caption.value and "Followers: 10,000 to 500,000" in caption.value
        for caption in at.caption
    )
    diagnostics = next(expander for expander in at.expander if expander.label == "Search diagnostics")
    assert diagnostics.proto.expanded is True


def test_review_state_distinguishes_pending_evidence_approved_and_rejected():
    pending = {
        "account_type": "creator",
        "kol_eligibility": "eligible",
        "profile_url": "https://www.youtube.com/@pending",
        "evidence_url": "https://www.youtube.com/watch?v=pending",
    }
    needs_evidence = {
        "account_type": "unknown",
        "kol_eligibility": "needs_review",
        "profile_url": "https://www.instagram.com/unknown/",
    }
    rejected = {
        "account_type": "brand",
        "kol_eligibility": "excluded",
        "profile_url": "https://www.instagram.com/brand/",
        "evidence_url": "https://www.instagram.com/p/brand/",
    }

    assert app.discovery_review_status(pending) == "Pending"
    assert app.discovery_review_status(needs_evidence) == "Needs evidence"
    assert app.discovery_review_status(rejected) == "Rejected"
    assert app.discovery_review_status(pending, already_in_history=True) == "Approved"

    explicitly_held = {
        **pending,
        "review_status": "needs_evidence",
    }
    assert app.discovery_review_status(explicitly_held) == "Needs evidence"


def test_search_history_display_is_compact_and_omits_candidate_fingerprints_and_paths():
    rows = app.search_run_display_rows(
        [
            {
                "run_id": "1234567890abcdef",
                "status": "partial",
                "platform": "youtube",
                "market": "North America",
                "topic_summary": "urban cycling",
                "candidate_count": 7,
                "excluded_count": 2,
                "source_mode": "free_public_web",
                "finished_at": "2026-07-22T08:00:00+00:00",
                "comparison": {"new_count": 3, "repeated_count": 4, "missing_count": 1},
                "candidate_fingerprints": ["private-fingerprint"],
                "artifact_paths": {"csv": "private-local-export.csv"},
            }
        ]
    )

    assert rows == [
        {
            "run_id": "1234567890ab",
            "status": "partial",
            "platform": "youtube",
            "market": "North America",
            "topics": "urban cycling",
            "candidates": 7,
            "filtered": 2,
            "new": 3,
            "repeated": 4,
            "missing": 1,
            "source": "free_public_web",
            "finished_at": "2026-07-22T08:00:00+00:00",
            "error": "",
        }
    ]


def test_search_status_never_labels_failed_or_partial_runs_as_complete():
    failed = app.search_run_ui_state({"status": "failed"})
    partial = app.search_run_ui_state({"status": "partial"})
    success = app.search_run_ui_state({"status": "success"})

    assert failed["label"] == "Search failed"
    assert failed["state"] == "error"
    assert partial["label"] == "Search partially complete"
    assert success["label"] == "Search complete"


def test_monitor_candidate_review_rows_preserve_source_index_and_rejection_reason():
    accepted, rejected = app.monitor_candidate_review_rows(
        [
            {
                "source": "youtube",
                "platform": "youtube",
                "source_url": "https://www.youtube.com/watch?v=creator",
                "author_name": "Alex Rides",
                "author_handle": "alexrides",
                "author_profile_url": "https://www.youtube.com/@alexrides",
                "title": "Independent cycling creator review",
                "content_excerpt": "I publish cycling tutorials and reviews.",
            },
            {
                "source": "instagram",
                "platform": "instagram",
                "source_url": "https://www.instagram.com/p/store/",
                "author_name": "Downtown Bike Shop",
                "author_handle": "downtownbikeshop",
                "author_profile_url": "https://www.instagram.com/downtownbikeshop/",
                "account_type": "retailer",
            },
        ]
    )

    assert accepted[0]["_mention_index"] == 0
    assert accepted[0]["evidence_url"].endswith("watch?v=creator")
    assert rejected[0]["index"] == 1
    assert rejected[0]["reason_code"] == "excluded_retailer"


def test_discovery_review_uses_selectable_dataframe_for_approval():
    script = """
import pandas as pd
import streamlit as st
from influencer_marketing_system import app

original_last30days_panel = app.render_last30days_status_panel
app.render_last30days_status_panel = lambda *args, **kwargs: None
original_quality_loader = app.load_instagram_discovery_quality
original_library_loader = app.load_historical_library
original_candidate_loader = app.load_discovery_candidates
app.load_instagram_discovery_quality = lambda: {}
app.load_historical_library = lambda: pd.DataFrame([
    {"creator_id": "approved", "profile_url": "https://www.youtube.com/@approved"}
])
app.load_discovery_candidates = lambda: ([
    {
        "creator_id": "pending",
        "name": "Pending creator",
        "handle": "pending",
        "platform": "youtube",
        "profile_url": "https://www.youtube.com/@pending",
        "evidence_url": "https://www.youtube.com/watch?v=pending",
        "account_type": "creator",
        "kol_eligibility": "eligible",
        "source": "test",
    },
    {
        "creator_id": "needs-evidence",
        "name": "Needs evidence",
        "handle": "needs-evidence",
        "platform": "instagram",
        "profile_url": "https://www.instagram.com/needs-evidence/",
        "account_type": "unknown",
        "kol_eligibility": "needs_review",
        "source": "test",
    },
    {
        "creator_id": "rejected",
        "name": "Retail brand",
        "handle": "retailbrand",
        "platform": "instagram",
        "profile_url": "https://www.instagram.com/retailbrand/",
        "evidence_url": "https://www.instagram.com/p/retailbrand/",
        "account_type": "brand",
        "kol_eligibility": "excluded",
        "source": "test",
    },
    {
        "creator_id": "approved",
        "name": "Approved creator",
        "handle": "approved",
        "platform": "youtube",
        "profile_url": "https://www.youtube.com/@approved",
        "evidence_url": "https://www.youtube.com/watch?v=approved",
        "account_type": "creator",
        "kol_eligibility": "eligible",
        "source": "test",
    },
], "")

try:
    app.render_discover_new_kols()
finally:
    app.render_last30days_status_panel = original_last30days_panel
    app.load_instagram_discovery_quality = original_quality_loader
    app.load_historical_library = original_library_loader
    app.load_discovery_candidates = original_candidate_loader
"""
    at = AppTest.from_string(script, default_timeout=20)
    at.session_state["discovery_evidence_review_table"] = {
        "selection": {"rows": [0], "columns": [], "cells": []}
    }
    at.run()

    assert not at.exception
    review_table = at.dataframe[0].value
    assert set(review_table["review_status"]) == {"Pending", "Needs evidence", "Rejected", "Approved"}
    assert "evidence_url" in review_table.columns
    assert not any(widget.label == "Approve for analysis" for widget in at.multiselect)
    approve = next(widget for widget in at.button if widget.label == "Approve selected for L2/L3")
    assert approve.disabled is False
    assert any("1 can be approved" in caption.value for caption in at.caption)

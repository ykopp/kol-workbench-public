import csv
import io

from influencer_marketing_system.shared.exporter import CANDIDATE_EXPORT_FIELDS
from influencer_marketing_system.shared.exporter import candidate_pool_csv
from influencer_marketing_system.shared.exporter import prepare_candidate_export_rows


def test_prepare_candidate_export_rows_keeps_operations_fields_and_formats_links():
    rows = prepare_candidate_export_rows(
        [
            {
                "creator_id": "creator_1",
                "priority": "P1",
                "name": "Creator One",
                "handle": "creatorone",
                "platform": "youtube",
                "profile_url": "https://www.youtube.com/@creatorone",
                "cooperation_score": 72.345,
                "scoring_confidence": 0.678,
                "recommended_objective": "review_authority",
                "objective_scores": {
                    "awareness": 61.236,
                    "review_authority": 82.345,
                    "conversion": 55.0,
                    "competitor_audience": 48.4,
                },
                "campaign_objective": "review_authority",
                "campaign_name": "North America Reviews",
                "suggested_product": "Ultra",
                "suggested_collab_type": "paid_review",
                "budget_range_usd": "$500-$800",
                "evidence_links": '["https://youtu.be/a", "https://youtu.be/b"]',
                "data_quality_notes": "unknown_recency",
                "recommendation_reason": "Strong review fit",
                "next_action": "validate evidence and contact",
                "owner": "LC",
            }
        ]
    )

    assert list(rows[0].keys()) == CANDIDATE_EXPORT_FIELDS
    assert rows[0]["evidence_links"] == "https://youtu.be/a | https://youtu.be/b"
    assert rows[0]["creator_id"] == "creator_1"
    assert rows[0]["campaign_name"] == "North America Reviews"
    assert rows[0]["cooperation_score"] == 72.34
    assert rows[0]["scoring_confidence"] == 0.68
    assert rows[0]["awareness_score"] == 61.24
    assert rows[0]["review_authority_score"] == 82.34
    assert rows[0]["conversion_score"] == 55.0
    assert rows[0]["competitor_audience_score"] == 48.4
    assert rows[0]["data_quality_notes"] == "unknown_recency"
    assert rows[0]["next_action"] == "validate evidence and contact"


def test_candidate_pool_csv_is_readable_with_declared_fields():
    csv_text = candidate_pool_csv(
        [
            {
                "priority": "reserve",
                "name": "Needs Review",
                "objective_scores": '{"awareness": 40, "review_authority": 35, "conversion": 20, "competitor_audience": 50}',
                "evidence_links": ["https://example.com/profile"],
                "data_quality_notes": "needs_manual_review",
            }
        ]
    )

    reader = csv.DictReader(io.StringIO(csv_text))
    row = next(reader)

    assert reader.fieldnames == CANDIDATE_EXPORT_FIELDS
    assert row["priority"] == "reserve"
    assert row["awareness_score"] == "40"
    assert row["competitor_audience_score"] == "50"
    assert row["evidence_links"] == "https://example.com/profile"
    assert row["data_quality_notes"] == "needs_manual_review"


def test_candidate_pool_csv_escapes_spreadsheet_formulas():
    csv_text = candidate_pool_csv(
        [
            {
                "creator_id": "creator_formula",
                "name": '=HYPERLINK("https://example.invalid","click")',
                "notes": "+SUM(1,1)",
            }
        ]
    )

    row = next(csv.DictReader(io.StringIO(csv_text)))
    assert row["name"].startswith("'=HYPERLINK")
    assert row["notes"] == "'+SUM(1,1)"

"""Multi-format data exporter for the Influencer Marketing System.

Supports TSV, JSON, Excel, and CSV output from model objects.
"""

import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))


from typing import Any, Dict, List, Optional

from influencer_marketing_system.shared.utils import write_json, write_tsv


CANDIDATE_EXPORT_FIELDS = [
    "creator_id",
    "priority",
    "name",
    "handle",
    "platform",
    "profile_url",
    "cooperation_score",
    "scoring_confidence",
    "recommended_objective",
    "awareness_score",
    "review_authority_score",
    "conversion_score",
    "competitor_audience_score",
    "campaign_name",
    "campaign_objective",
    "suggested_product",
    "suggested_collab_type",
    "budget_range_usd",
    "estimated_budget_usd",
    "quoted_price_usd",
    "outreach_status",
    "owner",
    "next_action",
    "contact_method",
    "evidence_links",
    "data_quality_notes",
    "recommendation_reason",
    "review_metrics",
    "notes",
]


def export_to_tsv(
    data: List[Dict[str, Any]],
    output_path: Path,
    fieldnames: Optional[List[str]] = None,
) -> Path:
    """Export data to TSV format."""
    write_tsv(output_path, [_spreadsheet_safe_row(row) for row in data], fieldnames)
    return output_path


def export_to_json(
    data: Any,
    output_path: Path,
    indent: int = 2,
) -> Path:
    """Export data to JSON format."""
    write_json(output_path, data)
    return output_path


def export_to_excel(
    sheets: Dict[str, List[Dict[str, Any]]],
    output_path: Path,
) -> Path:
    """Export multiple sheets to an Excel workbook."""
    import pandas as pd
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(str(output_path), engine="openpyxl") as writer:
        for sheet_name, rows in sheets.items():
            df = pd.DataFrame([_spreadsheet_safe_row(row) for row in rows])
            df.to_excel(writer, sheet_name=sheet_name, index=False)
    return output_path


def export_to_csv(
    data: List[Dict[str, Any]],
    output_path: Path,
    fieldnames: Optional[List[str]] = None,
) -> Path:
    """Export data to CSV format."""
    import csv
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None and data:
        fieldnames = list(data[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or [])
        writer.writeheader()
        writer.writerows(_spreadsheet_safe_row(row) for row in data)
    return output_path


def prepare_candidate_export_rows(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return outreach candidates in an operations-friendly CSV shape."""
    rows = []
    for candidate in candidates:
        row = dict(candidate)
        row["evidence_links"] = _format_links(row.get("evidence_links"))
        objective_scores = _parse_objective_scores(row.get("objective_scores"))
        row["awareness_score"] = objective_scores.get("awareness", "")
        row["review_authority_score"] = objective_scores.get("review_authority", "")
        row["conversion_score"] = objective_scores.get("conversion", "")
        row["competitor_audience_score"] = objective_scores.get("competitor_audience", "")
        for field in (
            "cooperation_score",
            "scoring_confidence",
            "awareness_score",
            "review_authority_score",
            "conversion_score",
            "competitor_audience_score",
        ):
            value = row.get(field)
            if isinstance(value, float):
                row[field] = round(value, 2)
        rows.append(
            _spreadsheet_safe_row(
                {field: row.get(field, "") for field in CANDIDATE_EXPORT_FIELDS}
            )
        )
    return rows


def candidate_pool_csv(candidates: List[Dict[str, Any]]) -> str:
    """Build CSV text for the outreach candidate pool."""
    import csv
    import io

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=CANDIDATE_EXPORT_FIELDS)
    writer.writeheader()
    writer.writerows(prepare_candidate_export_rows(candidates))
    return output.getvalue()


def _format_links(value: Any) -> str:
    if not value:
        return ""
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return value
        value = parsed
    if isinstance(value, list):
        return " | ".join(str(item) for item in value if item)
    return str(value)


def _parse_objective_scores(value: Any) -> Dict[str, Any]:
    if not value:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, ValueError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _spreadsheet_safe(value: Any) -> Any:
    """Prevent user-controlled text from being evaluated as a spreadsheet formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _spreadsheet_safe_row(row: Dict[str, Any]) -> Dict[str, Any]:
    return {key: _spreadsheet_safe(value) for key, value in row.items()}


def auto_export(
    data: List[Dict[str, Any]],
    base_path: Path,
    fieldnames: Optional[List[str]] = None,
    formats: Optional[List[str]] = None,
) -> List[Path]:
    """Export data to multiple formats at once.

    Args:
        data: List of records to export.
        base_path: Base file path (without extension).
        fieldnames: Column order for TSV/CSV.
        formats: List of formats to export ('tsv', 'json', 'excel').
                 Default: ['tsv', 'json'].

    Returns:
        List of output file paths.
    """
    if formats is None:
        formats = ["tsv", "json"]

    outputs: List[Path] = []
    for fmt in formats:
        if fmt == "tsv":
            outputs.append(export_to_tsv(data, base_path.with_suffix(".tsv"), fieldnames))
        elif fmt == "json":
            outputs.append(export_to_json(data, base_path.with_suffix(".json")))
        elif fmt == "excel":
            outputs.append(export_to_excel({"data": data}, base_path.with_suffix(".xlsx")))
        elif fmt == "csv":
            outputs.append(export_to_csv(data, base_path.with_suffix(".csv"), fieldnames))

    return outputs

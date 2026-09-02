"""Streamlit Web UI - Unified entry point for the Influencer Marketing System.

Run: streamlit run app.py
"""

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent
_WORKSPACE_ROOT = _PROJECT_ROOT.parent
for path in (_WORKSPACE_ROOT, _PROJECT_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import json
import os
import shutil
import subprocess
import time
from datetime import datetime
from importlib import import_module
from inspect import signature

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv(_WORKSPACE_ROOT / ".env")

try:
    import plotly.express as px
    HAS_PLOTLY = True
except ImportError:
    HAS_PLOTLY = False

st.set_page_config(
    page_title="KOL Workbench",
    page_icon="KW",
    layout="wide",
    initial_sidebar_state="auto",
)


def inject_design_system() -> None:
    """Apply the Lumos operations dashboard visual system."""
    st.markdown(
        """
        <style>
        :root {
            --lm-bg: #f6f8fb;
            --lm-panel: #ffffff;
            --lm-panel-soft: #f9fbfd;
            --lm-ink: #17202f;
            --lm-muted: #657086;
            --lm-border: #dce3ec;
            --lm-accent: #00a878;
            --lm-accent-2: #2f80ed;
            --lm-warn: #d97904;
            --lm-danger: #d64550;
            --lm-shadow: 0 12px 28px rgba(23, 32, 47, 0.08);
        }

        html, body, [data-testid="stAppViewContainer"] {
            background: var(--lm-bg);
            color: var(--lm-ink);
            font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        }

        [data-testid="stHeader"] {
            background: rgba(246, 248, 251, 0.82);
            backdrop-filter: blur(14px);
            border-bottom: 1px solid rgba(220, 227, 236, 0.72);
        }

        [data-testid="stSidebar"] {
            background: #101826;
            border-right: 1px solid rgba(255, 255, 255, 0.08);
        }

        [data-testid="stSidebar"] * {
            color: rgba(255, 255, 255, 0.86);
        }

        [data-testid="stSidebar"] [role="radiogroup"] label {
            border-radius: 8px;
            padding: 6px 8px;
            margin: 3px 0;
        }

        [data-testid="stSidebar"] [role="radiogroup"] label:hover {
            background: rgba(255, 255, 255, 0.08);
        }

        .block-container {
            padding-top: 2.2rem;
            padding-bottom: 4rem;
            max-width: 1420px;
        }

        h1, h2, h3 {
            letter-spacing: 0;
            color: var(--lm-ink);
        }

        h1 {
            font-size: 2rem;
            line-height: 1.12;
            font-weight: 760;
        }

        h2 {
            font-size: 1.32rem;
            font-weight: 720;
        }

        h3 {
            font-size: 1.02rem;
            font-weight: 700;
        }

        .lm-shell-title {
            padding: 20px 22px 18px;
            border: 1px solid var(--lm-border);
            background:
                linear-gradient(135deg, rgba(0, 168, 120, 0.08), rgba(47, 128, 237, 0.08) 54%, rgba(255, 255, 255, 0.70)),
                var(--lm-panel);
            box-shadow: var(--lm-shadow);
            border-radius: 8px;
            margin-bottom: 18px;
        }

        .lm-shell-title .lm-title-row {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 16px;
        }

        .lm-shell-title h1 {
            margin: 0;
            font-size: 2.15rem;
            line-height: 1.12;
            font-weight: 780;
        }

        .lm-shell-title p {
            margin: 8px 0 0;
            color: var(--lm-muted);
            max-width: 820px;
            font-size: 0.98rem;
        }

        .lm-tag {
            display: inline-flex;
            align-items: center;
            gap: 7px;
            white-space: nowrap;
            border: 1px solid rgba(0, 168, 120, 0.28);
            background: rgba(0, 168, 120, 0.10);
            color: #08765b;
            padding: 6px 10px;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 680;
        }

        .lm-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: var(--lm-accent);
            box-shadow: 0 0 0 4px rgba(0, 168, 120, 0.14);
        }

        .lm-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 12px;
            margin: 14px 0 18px;
        }

        .lm-card {
            background: var(--lm-panel);
            border: 1px solid var(--lm-border);
            border-radius: 8px;
            padding: 14px 15px;
            box-shadow: 0 7px 18px rgba(23, 32, 47, 0.045);
        }

        .lm-card-label {
            color: var(--lm-muted);
            font-size: 0.76rem;
            font-weight: 680;
            text-transform: uppercase;
            letter-spacing: 0.04em;
        }

        .lm-card-value {
            color: var(--lm-ink);
            font-size: 1.62rem;
            line-height: 1.08;
            font-weight: 760;
            margin-top: 8px;
        }

        .lm-card-note {
            color: var(--lm-muted);
            font-size: 0.82rem;
            margin-top: 6px;
        }

        .lm-status-row {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 10px;
            margin: 8px 0 10px;
        }

        .lm-status {
            background: var(--lm-panel);
            border: 1px solid var(--lm-border);
            border-radius: 8px;
            padding: 12px 14px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: 10px;
        }

        .lm-status strong {
            font-size: 0.94rem;
            color: var(--lm-ink);
        }

        .lm-status span {
            font-size: 0.78rem;
            color: var(--lm-muted);
        }

        .lm-pill-ok, .lm-pill-warn, .lm-pill-off {
            border-radius: 999px;
            padding: 5px 9px;
            font-size: 0.75rem;
            font-weight: 700;
        }

        .lm-pill-ok {
            color: #08765b;
            background: rgba(0, 168, 120, 0.11);
            border: 1px solid rgba(0, 168, 120, 0.26);
        }

        .lm-pill-warn {
            color: #8a5200;
            background: rgba(217, 121, 4, 0.10);
            border: 1px solid rgba(217, 121, 4, 0.24);
        }

        .lm-pill-off {
            color: #7b5360;
            background: rgba(214, 69, 80, 0.09);
            border: 1px solid rgba(214, 69, 80, 0.18);
        }

        div[data-testid="stMetric"] {
            background: var(--lm-panel);
            border: 1px solid var(--lm-border);
            border-radius: 8px;
            padding: 13px 14px;
            box-shadow: 0 7px 18px rgba(23, 32, 47, 0.045);
        }

        div[data-testid="stMetricLabel"] p {
            color: var(--lm-muted);
            font-weight: 680;
            font-size: 0.78rem;
        }

        div[data-testid="stMetricValue"] {
            color: var(--lm-ink);
            font-weight: 760;
        }

        .stButton > button, .stDownloadButton > button {
            border-radius: 8px;
            border: 1px solid var(--lm-border);
            font-weight: 700;
            letter-spacing: 0;
            min-height: 40px;
        }

        .stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"] {
            background: #17202f;
            border-color: #17202f;
        }

        .stTabs [data-baseweb="tab-list"] {
            gap: 6px;
            border-bottom: 1px solid var(--lm-border);
        }

        .stTabs [data-baseweb="tab"] {
            border-radius: 8px 8px 0 0;
            padding: 10px 13px;
            font-weight: 700;
            color: var(--lm-muted);
        }

        .stTabs [aria-selected="true"] {
            background: var(--lm-panel);
            color: var(--lm-ink);
            border: 1px solid var(--lm-border);
            border-bottom-color: var(--lm-panel);
        }

        [data-testid="stDataFrame"], .stDataFrame, .element-container iframe {
            border-radius: 8px;
        }

        div[data-testid="stExpander"] {
            border: 1px solid var(--lm-border);
            border-radius: 8px;
            background: var(--lm-panel);
            box-shadow: 0 5px 15px rgba(23, 32, 47, 0.035);
        }

        hr {
            border-color: var(--lm-border);
            margin: 1.4rem 0;
        }

        .lm-section-label {
            color: var(--lm-muted);
            font-size: 0.78rem;
            font-weight: 760;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            margin: 18px 0 8px;
        }

        @media (max-width: 900px) {
            .lm-grid, .lm-status-row {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
            .lm-shell-title .lm-title-row {
                flex-direction: column;
            }
        }

        @media (max-width: 640px) {
            .lm-grid, .lm-status-row {
                grid-template-columns: 1fr;
            }
            .block-container {
                padding-left: 1rem;
                padding-right: 1rem;
            }
            .lm-shell-title {
                padding: 18px 18px 16px;
            }
            .lm-shell-title h1 {
                font-size: 2rem;
                line-height: 1.14;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str, status: str = "Workspace ready") -> None:
    st.markdown(
        f"""
        <div class="lm-shell-title">
          <div class="lm-title-row">
            <div>
              <h1>{title}</h1>
              <p>{subtitle}</p>
            </div>
            <div class="lm-tag"><span class="lm-dot"></span>{status}</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def metric_grid(cards: list[tuple[str, str, str]]) -> None:
    html = '<div class="lm-grid">'
    for label, value, note in cards:
        html += (
            '<div class="lm-card">'
            f'<div class="lm-card-label">{label}</div>'
            f'<div class="lm-card-value">{value}</div>'
            f'<div class="lm-card-note">{note}</div>'
            '</div>'
        )
    html += "</div>"
    st.markdown(html, unsafe_allow_html=True)


def status_row(items: list[tuple]) -> None:
    html = '<div class="lm-status-row">'
    for item in items:
        title, detail, state = item[:3]
        if isinstance(state, str):
            pill = state
            state_key = state.strip().lower()
            if state_key == "ready":
                klass = "lm-pill-ok"
            elif state_key == "review":
                klass = "lm-pill-warn"
            else:
                klass = "lm-pill-off"
        else:
            pill = "Ready" if state else "Missing"
            klass = "lm-pill-ok" if state else "lm-pill-off"
        html += (
            '<div class="lm-status">'
            f'<div><strong>{title}</strong><br><span>{detail}</span></div>'
            f'<div class="{klass}">{pill}</div>'
            '</div>'
        )
    html += "</div>"
    st.markdown(html, unsafe_allow_html=True)

# ── Data paths ────────────────────────────────────────────
_DATA_DIR = _PROJECT_ROOT / "data"
_PROCESSED_DIR = _DATA_DIR / "processed"
_RAW_DIR = _DATA_DIR / "raw"
_REPORTS_DIR = _DATA_DIR / "reports"

PROFILES_PATH = _PROCESSED_DIR / "creator_profiles.tsv"
RANKING_PATH = _PROCESSED_DIR / "creator_ranking.json"
SUMMARY_PATH = _RAW_DIR / "collection_summary.json"
DATA_QUALITY_PATH = _RAW_DIR / "data_quality_summary.json"
ANALYSIS_RESULTS_PATH = _PROCESSED_DIR / "analysis_results.json"
INSTAGRAM_DISCOVERY_QUALITY_PATH = _RAW_DIR / "instagram_discovery_quality_summary.json"
INSTAGRAM_DISCOVERY_CANDIDATES_PATH = _RAW_DIR / "instagram_discovery_candidates.json"
INSTAGRAM_DISCOVERY_EXAMPLES_CSV_PATH = _RAW_DIR / "instagram_discovery_candidate_examples.csv"
INSTAGRAM_DISCOVERY_QUERIES_CSV_PATH = _RAW_DIR / "instagram_discovery_search_queries.csv"
INSTAGRAM_DISCOVERY_QUERY_DIAGNOSTICS_CSV_PATH = _RAW_DIR / "instagram_discovery_query_diagnostics.csv"
TIKTOK_DISCOVERY_QUALITY_PATH = _RAW_DIR / "tiktok_discovery_quality_summary.json"
TIKTOK_DISCOVERY_EXAMPLES_CSV_PATH = _RAW_DIR / "tiktok_discovery_candidate_examples.csv"
TIKTOK_DISCOVERY_QUERIES_CSV_PATH = _RAW_DIR / "tiktok_discovery_search_queries.csv"
TIKTOK_DISCOVERY_QUERY_DIAGNOSTICS_CSV_PATH = _RAW_DIR / "tiktok_discovery_query_diagnostics.csv"
LAST30DAYS_EVIDENCE_SUMMARY_PATH = _RAW_DIR / "last30days_evidence_summary.json"
OUTREACH_RESULTS_PATH = _PROCESSED_DIR / "outreach_results.json"

SENTIMENT_MONITOR_ROOT = _WORKSPACE_ROOT / "sentiment_monitor"
SENTIMENT_PROCESSED_DIR = SENTIMENT_MONITOR_ROOT / "data" / "processed"
SENTIMENT_REPORTS_DIR = SENTIMENT_MONITOR_ROOT / "reports"
SENTIMENT_RUN_SUMMARY_PATH = SENTIMENT_PROCESSED_DIR / "latest_run_summary.json"
SENTIMENT_PIPELINE_PATH = SENTIMENT_MONITOR_ROOT / "scripts" / "run_pipeline.py"

LUMOS_DISCOVERY_KEYWORDS = [
    "smart helmet",
    "bike commuter",
    "e-bike",
    "urban cycling",
    "family cycling",
    "helmet review",
    "bike safety",
]

LAST30DAYS_SKILL_PATHS = [
    Path.home() / ".agents" / "skills" / "last30days",
    Path.home() / ".codex" / "skills" / "last30days",
]
LAST30DAYS_SOURCE_LABELS = {
    "reddit": "Reddit",
    "youtube": "YouTube",
    "grounding": "Web grounding",
    "web": "Web grounding",
    "instagram": "Instagram",
    "tiktok": "TikTok",
}


def load_profiles() -> pd.DataFrame:
    """Load creator profiles as a DataFrame."""
    if PROFILES_PATH.exists():
        df = pd.read_csv(PROFILES_PATH, sep="\t")
        for col in ("followers", "total_posts", "confidence"):
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
        if "is_brand_collab" in df.columns:
            df["is_brand_collab"] = df["is_brand_collab"].apply(
                lambda v: str(v).strip().lower() in {"true", "1", "yes", "y"}
            )
        for col in df.select_dtypes(include=["object"]).columns:
            df[col] = df[col].fillna("")
        return df
    return pd.DataFrame()


def _load_store():
    from influencer_marketing_system.shared.data_store import DataStore

    return DataStore(data_root=_DATA_DIR)


def _kol_table_config() -> dict:
    return {
        "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
        "final_url": st.column_config.LinkColumn("最终链接", display_text="打开"),
        "evidence_links": st.column_config.LinkColumn("证据链接", display_text="打开"),
        "followers": st.column_config.NumberColumn("粉丝", format="%d"),
    }


def _rows_to_df(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    for col in ("followers", "cooperation_score", "lumos_fit_score", "similarity_score"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in df.select_dtypes(include=["object"]).columns:
        df[col] = df[col].fillna("")
    return df


def load_historical_library() -> pd.DataFrame:
    """Load retained KOL history, bootstrapping from existing profiles once."""
    store = _load_store()
    store.ensure_historical_library_from_profiles()
    return _rows_to_df(store.load_historical_library())


def load_discovery_candidates_df() -> pd.DataFrame:
    """Load newly discovered KOL candidates."""
    return _rows_to_df(_load_store().load_discovery_candidates())


def load_discovery_candidates(path: Path | None = None) -> tuple[list[dict], str]:
    """Load discovery candidates, preferring the preserved TSV pool over raw artifacts."""
    if path is not None:
        return load_raw_instagram_discovery_candidates(path)
    try:
        df = load_discovery_candidates_df()
        if not df.empty:
            return df.to_dict("records"), ""
    except Exception as exc:
        return [], f"Failed to read discovery_candidates.tsv: {str(exc)[:180]}"
    raw_rows, raw_error = load_raw_instagram_discovery_candidates()
    for row in raw_rows:
        row.setdefault("source_pool", "discovery")
        row.setdefault("needs_review", True)
    return raw_rows, raw_error


def load_combined_creator_pool() -> pd.DataFrame:
    """Return history + new candidates for similar/recommendation views."""
    history = load_historical_library()
    discovery = load_discovery_candidates_df()
    frames = [df for df in (history, discovery) if not df.empty]
    if not frames:
        return pd.DataFrame()
    combined = pd.concat(frames, ignore_index=True)
    key_cols = [c for c in ("creator_id", "profile_url", "platform", "name") if c in combined.columns]
    if key_cols:
        combined = combined.drop_duplicates(subset=key_cols, keep="last")
    return combined


def source_lookup_from_pool(pool: pd.DataFrame) -> dict:
    lookup = {}
    if pool.empty:
        return lookup
    for row in pool.to_dict("records"):
        keys = [
            str(row.get("creator_id", "")).strip().lower(),
            str(row.get("profile_url", "")).strip().rstrip("/").lower(),
            f"{str(row.get('platform', '')).strip().lower()}:{str(row.get('name', '')).strip().lower()}",
        ]
        for key in keys:
            if key:
                lookup[key] = row
    return lookup


def enrich_with_pool_context(rows: list[dict], pool: pd.DataFrame) -> list[dict]:
    lookup = source_lookup_from_pool(pool)
    enriched = []
    for item in rows:
        row = dict(item)
        keys = [
            str(row.get("creator_id", "")).strip().lower(),
            str(row.get("profile_url", "")).strip().rstrip("/").lower(),
            f"{str(row.get('platform', '')).strip().lower()}:{str(row.get('name', '')).strip().lower()}",
        ]
        context = next((lookup.get(key) for key in keys if lookup.get(key)), {})
        row["source_pool"] = context.get("source_pool", row.get("source_pool", "active_pool"))
        row["source_query"] = context.get("source_query", row.get("source_query", ""))
        row["link_status"] = context.get("link_status", row.get("link_status", ""))
        row["final_url"] = context.get("final_url", row.get("final_url", ""))
        row["needs_review"] = context.get("needs_review", row.get("needs_review", ""))
        enriched.append(row)
    return enriched


def lumos_recommendation_rows(limit: int = 50) -> list[dict]:
    saved_l3, _ = load_saved_l3_data()
    pool = load_combined_creator_pool()
    rows = saved_l3.get("results", []) if saved_l3 else []
    if not rows and not pool.empty:
        rows = pool.to_dict("records")
    enriched = enrich_with_pool_context(rows, pool)
    recommended = []
    for row in with_objective_score_columns(enriched):
        if row.get("link_status") == "not_found":
            continue
        objective_scores = {
            "awareness": _safe_sort_number(row.get("awareness_score", row.get("cooperation_score", 0))),
            "review_authority": _safe_sort_number(row.get("review_authority_score", row.get("cooperation_score", 0))),
            "conversion": _safe_sort_number(row.get("conversion_score", row.get("cooperation_score", 0))),
            "competitor_audience": _safe_sort_number(row.get("competitor_audience_score", row.get("cooperation_score", 0))),
        }
        base_score = _safe_sort_number(row.get("cooperation_score", row.get("confidence", 0)))
        lumos_fit = max(base_score, sum(objective_scores.values()) / max(len(objective_scores), 1))
        row["lumos_fit_score"] = round(lumos_fit, 2)
        row["recommended_objective"] = row.get("recommended_objective") or max(objective_scores, key=objective_scores.get)
        row["recommendation_reason"] = row.get("recommendation_reason") or "Matches Lumos cycling safety / commuter review context."
        row["recommendation_readiness"], row["readiness_note"] = l3_recommendation_readiness_detail(row)
        recommended.append(row)
    return sorted(recommended, key=lambda item: _safe_sort_number(item.get("lumos_fit_score")), reverse=True)[:limit]


def load_ranking() -> list:
    """Load ranking JSON."""
    if RANKING_PATH.exists():
        return json.loads(RANKING_PATH.read_text(encoding="utf-8"))
    return []


def load_data_quality() -> dict:
    if DATA_QUALITY_PATH.exists():
        try:
            return json.loads(DATA_QUALITY_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            return {"load_error": f"Failed to read data_quality_summary.json: {str(exc)[:180]}"}
    return {}


def load_instagram_discovery_quality() -> dict:
    if INSTAGRAM_DISCOVERY_QUALITY_PATH.exists():
        try:
            return json.loads(INSTAGRAM_DISCOVERY_QUALITY_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            return {
                "platform": "instagram",
                "load_error": f"Failed to read instagram_discovery_quality_summary.json: {str(exc)[:180]}",
            }
    return {}


def load_tiktok_discovery_quality() -> dict:
    if TIKTOK_DISCOVERY_QUALITY_PATH.exists():
        try:
            return json.loads(TIKTOK_DISCOVERY_QUALITY_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            return {
                "platform": "tiktok",
                "load_error": f"Failed to read tiktok_discovery_quality_summary.json: {str(exc)[:180]}",
            }
    return {}


def _first_existing_path(paths: list[Path]) -> Path | None:
    return next((path for path in paths if path.exists()), None)


def _safe_int(value) -> int:
    if isinstance(value, list):
        return len(value)
    if isinstance(value, dict):
        return len(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _first_present(data: dict, keys: tuple[str, ...]):
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None


def load_last30days_evidence_summary(path: Path | None = None) -> dict:
    """Load the saved last30days import summary without requiring the runtime."""
    summary_path = path or LAST30DAYS_EVIDENCE_SUMMARY_PATH
    if not summary_path.exists():
        return {"exists": False}
    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "exists": True,
            "load_error": f"Failed to read {summary_path.name}: {str(exc)[:180]}",
        }
    if not isinstance(data, dict):
        return {
            "exists": True,
            "load_error": f"{summary_path.name} did not contain a summary object.",
        }
    topic_value = _first_present(
        data,
        ("topic_count", "topics_imported", "imported_topic_count", "imported_topics", "topics"),
    )
    item_value = _first_present(
        data,
        (
            "item_count",
            "items_imported",
            "imported_item_count",
            "evidence_count",
            "evidence_items",
            "candidate_count",
            "appended_count",
            "items",
        ),
    )
    imported_at = _first_present(data, ("last_imported_at", "imported_at", "updated_at", "created_at", "generated_at"))
    return {
        "exists": True,
        "topic_count": _safe_int(topic_value),
        "item_count": _safe_int(item_value),
        "last_imported_at": str(imported_at or ""),
        "source_path": str(summary_path),
    }


def _last30days_python_status() -> dict:
    """Check for a Python 3.12+ runtime with short, bounded probes."""
    candidates = [sys.executable, "python3.13", "python3.12", "python3"]
    seen = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        resolved = candidate if Path(candidate).exists() else shutil.which(candidate)
        if not resolved:
            continue
        try:
            proc = subprocess.run(
                [
                    resolved,
                    "-c",
                    "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')",
                ],
                capture_output=True,
                text=True,
                timeout=1,
            )
        except Exception:
            continue
        if proc.returncode == 0:
            version = proc.stdout.strip()
            try:
                major, minor = (int(part) for part in version.split(".")[:2])
            except ValueError:
                continue
            if (major, minor) >= (3, 12):
                return {"ready": True, "label": f"Python {version}", "path": str(resolved)}
    return {"ready": False, "label": "Python 3.12+ not found", "path": ""}


def _call_last30days_adapter(func, data_root: Path) -> dict:
    params = signature(func).parameters
    if "data_root" in params:
        result = func(data_root=data_root)
    elif "root" in params:
        result = func(root=data_root)
    else:
        result = func()
    return result if isinstance(result, dict) else {}


@st.cache_data(ttl=300, show_spinner=False)
def load_last30days_diagnostics(data_root: str | None = None) -> dict:
    """Return display-safe last30days capability diagnostics."""
    root = Path(data_root) if data_root else _DATA_DIR
    skill_path = _first_existing_path(LAST30DAYS_SKILL_PATHS)
    python_status = _last30days_python_status()
    summary = load_last30days_evidence_summary(root / "raw" / LAST30DAYS_EVIDENCE_SUMMARY_PATH.name)
    base = {
        "adapter_ready": False,
        "runtime_ready": bool(skill_path and python_status["ready"]),
        "skill_path": str(skill_path or ""),
        "python": python_status,
        "available_sources": ["reddit", "youtube", "grounding"],
        "unavailable_sources": {
            "instagram": "Handled by Find KOLs via OpenCLI/public web",
            "tiktok": "Handled by Find KOLs via public web",
        },
        "summary": summary,
        "load_error": "",
    }

    try:
        module = import_module("influencer_marketing_system.scripts.import_last30days_evidence")
        diagnose = getattr(module, "diagnose_last30days", None) or getattr(module, "diagnose_runtime", None)
        if not callable(diagnose):
            base["load_error"] = "last30days adapter has no diagnose function yet."
            return base
        adapter = _call_last30days_adapter(diagnose, root)
    except ModuleNotFoundError:
        base["load_error"] = "last30days adapter is not installed yet."
        return base
    except Exception as exc:
        base["load_error"] = f"last30days diagnostics unavailable: {str(exc)[:180]}"
        return base

    base["adapter_ready"] = True
    base["runtime_ready"] = bool(adapter.get("runtime_ready", adapter.get("ready", base["runtime_ready"])))
    adapter_sources = adapter.get("available_sources") or adapter.get("sources_available") or adapter.get("sources")
    if isinstance(adapter_sources, dict):
        base["available_sources"] = [name for name, ready in adapter_sources.items() if ready]
        base["unavailable_sources"].update({name: "Unavailable" for name, ready in adapter_sources.items() if not ready})
    elif isinstance(adapter_sources, list):
        base["available_sources"] = [str(source) for source in adapter_sources]
    unavailable = adapter.get("unavailable_sources") or adapter.get("missing_sources") or {}
    if isinstance(unavailable, dict):
        base["unavailable_sources"].update({str(k): str(v) for k, v in unavailable.items()})
    # This workbench intentionally keeps direct Instagram/TikTok collection out
    # of last30days. Find KOLs owns those routes through OpenCLI/public web.
    base["available_sources"] = [
        source
        for source in base["available_sources"]
        if str(source).casefold() not in {"instagram", "tiktok"}
    ]
    base["unavailable_sources"]["instagram"] = "Handled by Find KOLs via OpenCLI/public web"
    base["unavailable_sources"]["tiktok"] = "Handled by Find KOLs via public web"
    if isinstance(adapter.get("summary"), dict):
        base["summary"] = {**base["summary"], **adapter["summary"]}
    return base


def last30days_status_cards(diagnostics: dict) -> list[tuple[str, str, str]]:
    sources = diagnostics.get("available_sources") or []
    labels = [LAST30DAYS_SOURCE_LABELS.get(str(source).lower(), str(source)) for source in sources]
    summary = diagnostics.get("summary", {})
    return [
        (
            "Recent Signals",
            "Ready" if diagnostics.get("runtime_ready") else "Optional",
            "Recent public evidence layer; app continues without it.",
        ),
        (
            "Available Sources",
            ", ".join(labels[:4]) if labels else "-",
            "Free signals first; no live research starts from this panel.",
        ),
        (
            "IG / TikTok",
            "Public web",
            "Free candidate discovery is included; direct platform metrics remain optional.",
        ),
        (
            "Saved Import",
            f"{summary.get('topic_count', 0)} topics / {summary.get('item_count', 0)} items"
            if summary.get("exists")
            else "No saved import",
            f"Last imported: {summary.get('last_imported_at') or '-'}" if summary.get("exists") else "Import summary not found yet.",
        ),
    ]


def render_last30days_status_panel(expanded: bool = False) -> None:
    diagnostics = load_last30days_diagnostics(str(_DATA_DIR))
    st.markdown('<div class="lm-section-label">Recent Signals / last30days</div>', unsafe_allow_html=True)
    metric_grid(last30days_status_cards(diagnostics))
    st.caption(
        "Recent public evidence / 近30天公开信号：Reddit、YouTube、public web 可作为轻量补充；"
        "Instagram/TikTok 支持免费公开网页候选发现，但不等同于平台官方完整索引。"
    )
    if diagnostics.get("load_error"):
        st.caption(diagnostics["load_error"])
    with st.expander("Recent signal details / 来源状态", expanded=expanded):
        available = diagnostics.get("available_sources") or []
        unavailable = diagnostics.get("unavailable_sources") or {}
        rows = []
        for source in ("reddit", "youtube", "grounding", "instagram", "tiktok"):
            source_key = source.lower()
            is_available = source_key in [str(item).lower() for item in available]
            rows.append(
                {
                    "source": LAST30DAYS_SOURCE_LABELS.get(source_key, source),
                    "status": "Available" if is_available else "Unavailable",
                    "note": unavailable.get(source_key, "") if not is_available else "Recent public evidence",
                }
            )
        st.dataframe(pd.DataFrame(rows), width="stretch")
        summary = diagnostics.get("summary", {})
        if summary.get("load_error"):
            st.warning(summary["load_error"])
        elif summary.get("exists"):
            st.caption(
                f"Saved summary: {summary.get('topic_count', 0)} topics / "
                f"{summary.get('item_count', 0)} items / {summary.get('last_imported_at') or '-'}"
            )


def load_raw_instagram_discovery_candidates(path: Path | None = None) -> tuple[list[dict], str]:
    """Load legacy raw Instagram candidates as a display fallback only."""
    candidates_path = path or INSTAGRAM_DISCOVERY_CANDIDATES_PATH
    if not candidates_path.exists():
        return [], ""
    try:
        data = json.loads(candidates_path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [row for row in data if isinstance(row, dict)], ""
        return [], f"{candidates_path.name} did not contain a candidate list."
    except Exception as exc:
        return [], f"Failed to read {candidates_path.name}: {str(exc)[:180]}"


def instagram_query_diagnostics_rows(instagram_quality: dict) -> list[dict]:
    """Return table-ready Instagram query diagnostics from quality summary JSON."""
    diagnostics = instagram_quality.get("diagnostics", {}) if instagram_quality else {}
    rows = diagnostics.get("query_diagnostics", [])
    output = []
    for row in rows:
        output.append(
            {
                "index": row.get("index", ""),
                "query": row.get("query", ""),
                "search_result_count": row.get("search_result_count", 0),
                "candidate_key_count": row.get("candidate_key_count", 0),
                "status": row.get("status", ""),
                "error": row.get("error", ""),
            }
        )
    return output


def _normalize_links(value) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(item) for item in parsed if str(item).strip()]
        except (TypeError, ValueError):
            pass
        return [part.strip() for part in raw.replace("\n", "|").split("|") if part.strip().startswith("http")]
    return []


def _first_link(value) -> str:
    links = _normalize_links(value)
    return links[0] if links else ""


def _confidence_value(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        confidence = float(value)
    except (TypeError, ValueError):
        return None
    if confidence > 1:
        confidence = confidence / 100
    return confidence


_INSUFFICIENT_EVIDENCE_TERMS = (
    "missing_content_evidence",
    "missing_l2_analysis",
    "missing evidence",
    "no evidence",
    "profile-only",
    "profile only",
    "insufficient",
    "coverage incomplete",
)

_MANUAL_REVIEW_TERMS = (
    "needs_manual_review",
    "manual_review",
    "manual review",
    "low_confidence",
)


def l3_recommendation_readiness_detail(row: dict) -> tuple[str, str]:
    """Return a reader-facing evidence/readiness label for an L3 recommendation."""
    links = _normalize_links(row.get("evidence_links")) or _normalize_links(row.get("evidence_url"))
    notes = str(row.get("data_quality_notes", "") or "").lower()
    confidence = _confidence_value(row.get("scoring_confidence"))
    collab_type = str(row.get("suggested_collab_type", "") or "").strip().lower()
    priority = str(row.get("priority", "") or "").strip().lower()

    needs_evidence = not links or any(term in notes for term in _INSUFFICIENT_EVIDENCE_TERMS)
    if needs_evidence:
        return "Needs evidence", "Data is insufficient; enrich evidence before outreach."

    manual_review = (
        collab_type == "manual_review"
        or priority == "reserve"
        or (confidence is not None and confidence < 0.5)
        or any(term in notes for term in _MANUAL_REVIEW_TERMS)
    )
    if manual_review:
        return "Manual review", "Evidence exists, but confidence or collaboration context needs human review."

    if confidence is None:
        return "Manual review", "Evidence exists; confirm scoring confidence before outreach."
    return "Evidence-backed", "Evidence links and scoring confidence are present."


def l3_recommendation_readiness(row: dict) -> str:
    return l3_recommendation_readiness_detail(row)[0]


def with_l3_readiness_columns(rows: list[dict]) -> list[dict]:
    output = []
    for item in rows:
        row = dict(item)
        label, note = l3_recommendation_readiness_detail(row)
        row["recommendation_readiness"] = label
        row["readiness_note"] = note
        output.append(row)
    return output


def _display_value(value) -> str:
    """Convert list/dict metadata into a stable table/filter string."""
    if value in (None, ""):
        return ""
    if isinstance(value, list):
        return " | ".join(str(item) for item in value if str(item).strip())
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def active_targeting_constraints(targeting: dict | None) -> list[str]:
    """Return concise labels for targeting constraints selected by the user."""
    targeting = targeting or {}
    labels = {
        "creator_types": "Creator type",
        "creator_age_band": "Creator age",
        "audience_age_band": "Audience age",
        "audience_focus": "Audience focus",
        "audience_interests": "Audience interests",
        "content_language": "Content language",
    }
    constraints = []
    for field, label in labels.items():
        value = targeting.get(field)
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value if str(item).strip())
        if value not in (None, "", []):
            constraints.append(f"{label}: {value}")
    follower_min = targeting.get("follower_min")
    follower_max = targeting.get("follower_max")
    if follower_min is not None or follower_max is not None:
        lower = f"{int(follower_min):,}" if follower_min is not None else "any"
        upper = f"{int(follower_max):,}" if follower_max is not None else "any"
        constraints.append(f"Followers: {lower} to {upper}")
    return constraints


def discovery_review_status(row: dict, *, already_in_history: bool = False) -> str:
    """Map stored evidence and eligibility signals to a reader-facing review state."""
    stored_status = str(row.get("review_status", "") or "").strip().lower()
    if already_in_history or stored_status == "approved":
        return "Approved"
    if stored_status == "needs_evidence":
        return "Needs evidence"
    account_type = str(row.get("account_type", "unknown") or "unknown").lower()
    if (
        stored_status == "rejected"
        or str(row.get("kol_eligibility", "")).lower() == "excluded"
        or account_type in {"organization", "brand", "media", "ibd_retailer", "retailer", "publication", "company"}
    ):
        return "Rejected"
    evidence_url = _first_link(row.get("evidence_url")) or _first_link(row.get("evidence_links"))
    needs_evidence = (
        str(row.get("kol_eligibility", "")).lower() == "needs_review"
        or account_type == "unknown"
        or not evidence_url
        or not str(row.get("profile_url", "") or "").strip()
    )
    return "Needs evidence" if needs_evidence else "Pending"


def creator_context_lookup(
    profiles: pd.DataFrame | None = None,
    discovery_candidates: list[dict] | pd.DataFrame | None = None,
) -> dict[str, dict]:
    """Build creator_id keyed source context from history and candidate artifacts."""
    profiles = profiles if profiles is not None else load_profiles()
    if discovery_candidates is None:
        discovery_candidates, _ = load_discovery_candidates()
    if isinstance(discovery_candidates, pd.DataFrame):
        discovery_rows = discovery_candidates.to_dict("records") if not discovery_candidates.empty else []
    else:
        discovery_rows = discovery_candidates
    context: dict[str, dict] = {}
    if not profiles.empty:
        for row in profiles.to_dict("records"):
            creator_id = row.get("creator_id", "")
            if creator_id:
                context[creator_id] = {
                    "library_context": "history",
                    "source_context": row.get("source", "historical_library"),
                    "profile_url": row.get("profile_url", ""),
                }
    for row in discovery_rows:
        creator_id = row.get("creator_id", "")
        if creator_id and creator_id not in context:
            context[creator_id] = {
                "library_context": "candidate",
                "source_context": row.get("source_query") or row.get("source") or row.get("source_pool", "discovery_candidate"),
                "profile_url": row.get("profile_url", ""),
            }
    return context


def add_context_and_link_columns(rows: list[dict], context: dict[str, dict] | None = None) -> list[dict]:
    """Return display rows with stable profile/evidence/context columns."""
    context = context or {}
    output = []
    for item in rows:
        row = dict(item)
        row_context = context.get(row.get("creator_id", ""), {})
        row["library_context"] = row.get("library_context") or row_context.get("library_context", "")
        row["source_context"] = row.get("source_context") or row.get("source") or row_context.get("source_context", "")
        row["profile_url"] = row.get("profile_url") or row_context.get("profile_url", "")
        row["evidence_url"] = row.get("evidence_url") or _first_link(row.get("evidence_links"))
        if any(key in row for key in ("priority", "scoring_confidence", "suggested_collab_type", "data_quality_notes")):
            row["recommendation_readiness"], row["readiness_note"] = l3_recommendation_readiness_detail(row)
        output.append(row)
    return output


def instagram_search_results_template_csv() -> str:
    """Return a starter CSV for importing external Instagram search results."""
    return (
        "title,snippet,url,query\n"
        '"North America bike commuter","Urban cycling creator with helmet review posts",'
        '"https://www.instagram.com/example_creator/","site:instagram.com bike commuter helmet"\n'
    )


def tiktok_search_results_template_csv() -> str:
    """Return a starter CSV for importing external TikTok search results."""
    return (
        "title,snippet,url,query\n"
        '"North America cycling creator","Public TikTok result about commuter safety",'
        '"https://www.tiktok.com/@example_creator/video/1234567890","site:tiktok.com/@ bike commuter helmet"\n'
    )


def load_text_file(path: Path) -> tuple[str, str]:
    """Read a small app artifact as text and return a displayable error on failure."""
    if not path.exists():
        return "", ""
    try:
        return path.read_text(encoding="utf-8"), ""
    except Exception as exc:
        return "", f"Failed to read {path.name}: {str(exc)[:180]}"


def load_instagram_session_health() -> dict:
    """Return lightweight Instagram browser-state status without opening a browser."""
    try:
        from influencer_marketing_system.layer1_collection.sources.instagram_source import InstagramDataSource

        return InstagramDataSource().health_check()
    except Exception as exc:
        return {
            "platform": "instagram",
            "status": "unavailable",
            "message": str(exc)[:200],
        }


def load_pipeline_health(data_root: Path | None = None) -> dict:
    """Load artifact health with display-safe failure handling."""
    try:
        from influencer_marketing_system.scripts.health_check import run_health_check

        return run_health_check(data_root or _DATA_DIR)
    except Exception as exc:
        return {
            "ok": False,
            "issues": [f"Pipeline health check failed: {str(exc)[:180]}"],
            "warnings": [],
        }


def pipeline_health_messages(summary: dict | None, keywords: tuple[str, ...] | None = None) -> tuple[list[str], list[str]]:
    """Return health issues/warnings, optionally filtered by artifact or layer keywords."""
    if not summary:
        return [], []
    keyword_set = tuple(k.lower() for k in (keywords or ()))

    def matches(message: str) -> bool:
        if not keyword_set:
            return True
        msg = message.lower()
        return any(keyword in msg for keyword in keyword_set)

    issues = [str(message) for message in summary.get("issues", []) if matches(str(message))]
    warnings = [str(message) for message in summary.get("warnings", []) if matches(str(message))]
    return issues, warnings


def pipeline_step_status(artifact_exists: bool, summary: dict | None, keywords: tuple[str, ...]) -> str:
    if not artifact_exists:
        return "Missing"
    issues, warnings = pipeline_health_messages(summary, keywords)
    if issues:
        return "Repair"
    if warnings:
        return "Review"
    return "Ready"


def render_pipeline_health(summary: dict | None, keywords: tuple[str, ...] | None = None) -> None:
    """Render health messages prominently for non-technical review."""
    issues, warnings = pipeline_health_messages(summary, keywords)
    if issues:
        st.error("Pipeline health needs attention\n" + "\n".join(f"- {issue}" for issue in issues))
    if warnings:
        st.warning("Pipeline health warnings\n" + "\n".join(f"- {warning}" for warning in warnings))


def load_saved_l2_data(path: Path | None = None) -> tuple[dict | None, str]:
    """Load saved L2 analysis data for the app without hiding parse errors."""
    analysis_path = path or ANALYSIS_RESULTS_PATH
    if not analysis_path.exists():
        return None, ""
    try:
        ar = json.loads(analysis_path.read_text(encoding="utf-8"))
        return {
            "creator_results": ar.get("creator_results", []),
            "competitor": ar.get("competitor_strategy", {}),
            "trends": ar.get("industry_trends", {}),
            "data_quality": ar.get("data_quality", {}),
        }, ""
    except Exception as exc:
        return None, f"Failed to read analysis_results.json: {str(exc)[:180]}"


def load_saved_l3_data(path: Path | None = None) -> tuple[dict | None, str]:
    """Load saved L3 outreach data for the app without hiding parse errors."""
    result_path = path or OUTREACH_RESULTS_PATH
    if not result_path.exists():
        return None, ""
    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
        is_legacy = "recommendations" not in data and "top_recommendations" in data
        results = data.get("recommendations", data.get("top_recommendations", []))
        data_quality = data.get("data_quality", {})
        missing_data_quality = "data_quality" not in data
        if is_legacy or missing_data_quality:
            data_quality = dict(data_quality) if isinstance(data_quality, dict) else {}
            warnings = data_quality.get("warnings") or []
            if not isinstance(warnings, list):
                warnings = [str(warnings)]
            if is_legacy:
                warnings.append(
                    "Saved L3 result uses legacy top_recommendations format; rerun L3 to refresh data quality coverage."
                )
            if missing_data_quality:
                warnings.append(
                    "Saved L3 result is missing data_quality coverage; rerun L3 before making outreach decisions."
                )
            data_quality["warnings"] = warnings
        return {
            "results": results,
            "db_stats": data.get("db_stats", {}),
            "data_quality": data_quality,
            "shortlist": [r for r in results if r.get("priority") in ("P0", "P1")],
        }, ""
    except Exception as exc:
        return None, f"Failed to read outreach_results.json: {str(exc)[:180]}"


def load_candidate_pool(
    status_filter: str = "全部",
    priority_filter: str = "全部",
    db_path: Path | None = None,
) -> tuple[list[dict], dict, str]:
    """Load L3 candidate pool and return a displayable error on failure."""
    try:
        from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import CandidateDB

        db = CandidateDB(db_path=db_path or (_DATA_DIR / "candidates.db"))
        status_arg = None if status_filter == "全部" else status_filter
        priority_arg = None if priority_filter == "全部" else priority_filter
        return db.query(status=status_arg, priority=priority_arg, limit=200), db.stats(), ""
    except Exception as exc:
        return [], {}, f"Failed to load candidate pool: {str(exc)[:180]}"


def format_status_history_rows(rows: list[dict]) -> list[dict]:
    """Normalize candidate status history rows for Streamlit display."""
    output = []
    for row in rows:
        output.append(
            {
                "changed_at": row.get("changed_at", ""),
                "from": row.get("old_status", ""),
                "to": row.get("new_status", ""),
                "notes": row.get("notes", ""),
            }
        )
    return output


def with_objective_score_columns(rows: list[dict]) -> list[dict]:
    """Expand objective_scores into table-friendly columns."""
    expanded = []
    for item in rows:
        row = dict(item)
        scores = row.get("objective_scores") or {}
        if isinstance(scores, str):
            try:
                parsed = json.loads(scores)
            except (TypeError, ValueError):
                parsed = {}
            scores = parsed if isinstance(parsed, dict) else {}
        if isinstance(scores, dict):
            row["awareness_score"] = scores.get("awareness", "")
            row["review_authority_score"] = scores.get("review_authority", "")
            row["conversion_score"] = scores.get("conversion", "")
            row["competitor_audience_score"] = scores.get("competitor_audience", "")
        expanded.append(row)
    return expanded


OBJECTIVE_SORT_FIELDS = {
    "综合评分": "cooperation_score",
    "曝光破圈": "awareness_score",
    "评测背书": "review_authority_score",
    "转化带货": "conversion_score",
    "竞品受众截流": "competitor_audience_score",
}


def sort_recommendations_for_objective(rows: list[dict], label: str) -> list[dict]:
    """Sort L3 recommendations by the selected marketing objective."""
    expanded = with_objective_score_columns(rows)
    sort_field = OBJECTIVE_SORT_FIELDS.get(label, "cooperation_score")
    return sorted(expanded, key=lambda row: _safe_sort_number(row.get(sort_field)), reverse=True)


def target_view_rows(rows: list[dict], limit: int = 5) -> list[dict]:
    """Build target-oriented report rows from L2 or L3 result shapes."""
    output = []
    for row in with_objective_score_columns(rows):
        awareness = row.get("awareness_score")
        review = row.get("review_authority_score")
        conversion = row.get("conversion_score")
        competitor = row.get("competitor_audience_score")
        if awareness == "":
            awareness = row.get("content_spread_score", row.get("composite_score", ""))
        if review == "":
            review = row.get("content_quality_score", row.get("composite_score", ""))
        if conversion == "":
            conversion = row.get("audience_match_score", row.get("composite_score", ""))
        if competitor == "":
            competitor = row.get("audience_match_score", row.get("composite_score", ""))
        score_map = {
            "曝光破圈": _safe_sort_number(awareness),
            "评测背书": _safe_sort_number(review),
            "转化带货": _safe_sort_number(conversion),
            "竞品受众截流": _safe_sort_number(competitor),
        }
        best_target = max(score_map, key=score_map.get)
        output.append(
            {
                "name": row.get("name", ""),
                "platform": row.get("platform", ""),
                "best_target": best_target,
                "best_target_score": round(score_map[best_target], 2),
                "awareness_score": round(score_map["曝光破圈"], 2),
                "review_authority_score": round(score_map["评测背书"], 2),
                "conversion_score": round(score_map["转化带货"], 2),
                "competitor_audience_score": round(score_map["竞品受众截流"], 2),
            }
        )
    return sorted(output, key=lambda item: item["best_target_score"], reverse=True)[:limit]


def l3_data_quality_summary(l3_data: dict | None) -> dict:
    if not l3_data:
        return {
            "analysis_rows_loaded": None,
            "unique_creators_for_scoring": None,
            "profiles_without_l2_analysis": None,
            "analysis_coverage_ratio": None,
            "warnings": [],
        }
    quality = l3_data.get("data_quality") or {}
    warnings = quality.get("warnings") or []
    if not isinstance(warnings, list):
        warnings = [str(warnings)]
    return {
        "analysis_rows_loaded": quality.get("analysis_rows_loaded"),
        "unique_creators_for_scoring": quality.get("unique_creators_for_scoring"),
        "profiles_without_l2_analysis": quality.get("profiles_without_l2_analysis"),
        "analysis_coverage_ratio": quality.get("analysis_coverage_ratio"),
        "warnings": [str(item) for item in warnings if item],
    }


def l3_data_quality_warnings(l3_data: dict | None) -> tuple[int | None, list[str]]:
    summary = l3_data_quality_summary(l3_data)
    return summary["analysis_rows_loaded"], summary["warnings"]


def l3_data_quality_caption(l3_data: dict | None) -> str:
    summary = l3_data_quality_summary(l3_data)
    rows_loaded = summary["analysis_rows_loaded"]
    if rows_loaded is None:
        return ""
    unique_count = summary["unique_creators_for_scoring"]
    missing_count = summary["profiles_without_l2_analysis"]
    coverage = summary["analysis_coverage_ratio"]
    if coverage is None or unique_count is None or missing_count is None:
        return f"L2 analysis rows loaded into L3 scoring: {rows_loaded}"
    return (
        f"L2 analysis coverage: {coverage * 100:.1f}% "
        f"({rows_loaded} analysis rows, {unique_count} unique creators, "
        f"{missing_count} profile-only)"
    )


def _first_number(source: dict | None, keys: tuple[str, ...]) -> float | None:
    source = source or {}
    for key in keys:
        if key in source:
            try:
                return float(source[key])
            except (TypeError, ValueError):
                continue
    return None


def _format_percent(value: float | None) -> str:
    if value is None:
        return "-"
    percent = value * 100 if value <= 1 else value
    return f"{percent:.0f}%"


def l3_readiness_counts(rows: list[dict] | None) -> dict[str, int]:
    counts = {"Evidence-backed": 0, "Needs evidence": 0, "Manual review": 0}
    for row in rows or []:
        label = l3_recommendation_readiness(row)
        counts[label] = counts.get(label, 0) + 1
    return counts


def trust_coverage_cards(
    health: dict | None = None,
    data_quality: dict | None = None,
    l3_data: dict | None = None,
) -> list[tuple[str, str, str]]:
    """Build compact trust and evidence coverage cards from current or legacy summaries."""
    health = health or {}
    data_quality = data_quality or {}
    l3_data = l3_data or {}
    health_l3 = {"data_quality": health.get("l3_data_quality", {})}
    l3_summary = l3_data_quality_summary(l3_data if l3_data.get("data_quality") else health_l3)

    health_coverage = _first_number(
        health,
        (
            "evidence_coverage_ratio",
            "content_evidence_coverage_ratio",
            "l2_evidence_coverage_ratio",
            "l3_evidence_coverage_ratio",
            "evidence_coverage_pct",
            "content_evidence_coverage_pct",
        ),
    )
    covered_creators = _first_number(
        health,
        ("evidence_covered_creator_count", "creators_with_evidence", "covered_creator_count"),
    )
    if covered_creators is None:
        covered_creators = _first_number(data_quality, ("covered_creator_count",))
    total_creators = _first_number(health, ("creator_profile_count", "total_creator_count", "profile_count"))
    if health_coverage is not None:
        coverage_value = _format_percent(health_coverage)
        coverage_note = "Health-check evidence coverage"
    elif covered_creators is not None and total_creators:
        coverage_value = f"{int(covered_creators)}/{int(total_creators)}"
        coverage_note = "Creators with supporting evidence"
    else:
        coverage_value = _format_percent(l3_summary["analysis_coverage_ratio"])
        coverage_note = "L3 analysis coverage fallback"

    evidence_rows = _first_number(health, ("evidence_row_count", "content_metric_count"))
    if evidence_rows is None:
        evidence_rows = _first_number(data_quality, ("content_metric_count",))

    readiness_counts = l3_readiness_counts(l3_data.get("results", []))
    needs_enrichment = readiness_counts.get("Needs evidence", 0)
    if not l3_data.get("results"):
        profiles_without_l2 = l3_summary.get("profiles_without_l2_analysis")
        if profiles_without_l2 is not None:
            needs_enrichment = int(profiles_without_l2)
        elif data_quality.get("low_confidence_count") is not None:
            needs_enrichment = int(data_quality.get("low_confidence_count") or 0)

    return [
        ("Evidence Coverage", coverage_value, coverage_note),
        ("Evidence Samples", str(int(evidence_rows or 0)), "Traceable rows available for scoring"),
        ("Evidence-backed", str(readiness_counts.get("Evidence-backed", 0)), "Rows with evidence and usable confidence"),
        ("Needs Enrichment", str(needs_enrichment), "Data insufficient; enrich before outreach"),
    ]


def render_trust_coverage_panel(
    health: dict | None = None,
    data_quality: dict | None = None,
    l3_data: dict | None = None,
) -> None:
    st.markdown('<div class="lm-section-label">Trust / Coverage</div>', unsafe_allow_html=True)
    metric_grid(trust_coverage_cards(health, data_quality, l3_data))


def _safe_sort_number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return -1.0


def creator_engagement_rate_map(metrics: list[object]) -> dict[str, float]:
    """Average known content engagement rates by creator without inventing missing data."""
    grouped: dict[str, list[float]] = {}
    for metric in metrics:
        creator_id = str(getattr(metric, "creator_id", "") or "").strip()
        value = getattr(metric, "engagement_rate", None)
        if not creator_id or value is None:
            continue
        try:
            grouped.setdefault(creator_id, []).append(float(value))
        except (TypeError, ValueError):
            continue
    return {
        creator_id: sum(values) / len(values)
        for creator_id, values in grouped.items()
        if values
    }


class PipelineRunResult(str):
    """String-like subprocess output with an explicit success flag."""

    def __new__(
        cls,
        output: str,
        *,
        ok: bool,
        returncode: int | None = None,
        status: str | None = None,
    ):
        obj = str.__new__(cls, output)
        obj.ok = ok
        obj.returncode = returncode
        obj.status = status or ("success" if ok else "failed")
        return obj


def pipeline_run_succeeded(result: object) -> bool:
    if isinstance(result, PipelineRunResult):
        return result.ok
    text = str(result or "").strip()
    return bool(text) and not text.lower().startswith("error:")


def run_pipeline(
    mode: str,
    platforms: str = "youtube",
    follower_range: tuple = (0, 5000000),
    instagram_live_max_queries: int = 2,
    instagram_live_max_results: int = 20,
    instagram_enrich: bool = False,
    instagram_session_enrich: bool = False,
    instagram_session_max_profiles: int = 5,
    instagram_search_results_file: str = "",
    instagram_firecrawl: bool = False,
    tiktok_live_max_queries: int = 2,
    tiktok_live_max_results: int = 20,
    tiktok_search_results_file: str = "",
    tiktok_firecrawl: bool = False,
) -> str:
    """Run the L1 pipeline as a subprocess and return output."""
    follower_min, follower_max = follower_range
    cmd = [
        sys.executable,
        "-m",
        "influencer_marketing_system",
        "--mode",
        mode,
        "--platforms",
        platforms,
        "--follower-min",
        str(follower_min),
        "--follower-max",
        str(follower_max),
        "--instagram-live-max-queries",
        str(instagram_live_max_queries),
        "--instagram-live-max-results",
        str(instagram_live_max_results),
        "--tiktok-live-max-queries",
        str(tiktok_live_max_queries),
        "--tiktok-live-max-results",
        str(tiktok_live_max_results),
    ]
    if instagram_search_results_file.strip():
        cmd.extend(["--instagram-search-results-file", instagram_search_results_file.strip()])
    if instagram_firecrawl:
        cmd.append("--instagram-firecrawl")
    if tiktok_search_results_file.strip():
        cmd.extend(["--tiktok-search-results-file", tiktok_search_results_file.strip()])
    if tiktok_firecrawl:
        cmd.append("--tiktok-firecrawl")
    if instagram_enrich:
        cmd.append("--instagram-enrich")
    if instagram_session_enrich:
        cmd.append("--instagram-session-enrich")
        cmd.extend(["--instagram-session-max-profiles", str(instagram_session_max_profiles)])
    try:
        proc = subprocess.run(
            cmd,
            cwd=_PROJECT_ROOT.parent,
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = proc.stdout + ((proc.stderr or "") if proc.returncode != 0 else "")
        if proc.returncode != 0:
            output = f"Pipeline failed with exit code {proc.returncode}.\n{output}".strip()
        return PipelineRunResult(output, ok=proc.returncode == 0, returncode=proc.returncode)
    except subprocess.TimeoutExpired:
        return PipelineRunResult("Error: Pipeline timed out after 120 seconds.", ok=False, returncode=None)
    except Exception as e:
        return PipelineRunResult(f"Error: {e}", ok=False, returncode=None)


def run_skill_powered_discovery(
    platform: str = "instagram",
    market: str = "North America",
    max_results: int = 50,
    live_web: bool = False,
    firecrawl: bool = False,
    enrich: bool = False,
    search_results_file: str = "",
    queries: list[str] | None = None,
) -> str:
    """Run the brand-KOL skill-backed discovery CLI and persist candidates."""
    cmd = [
        sys.executable,
        "-m",
        "influencer_marketing_system.scripts.discover_kol_candidates",
        "--platform",
        platform.lower(),
        "--market",
        market,
        "--max-results",
        str(max_results),
        "--data-root",
        str(_DATA_DIR),
    ]
    if live_web:
        cmd.append("--live-web")
    if firecrawl:
        cmd.append("--firecrawl")
    if enrich:
        cmd.append("--enrich")
    if search_results_file.strip():
        cmd.extend(["--search-results-file", search_results_file.strip()])
    for query in queries or []:
        if query.strip():
            cmd.extend(["--query", query.strip()])
    try:
        proc = subprocess.run(
            cmd,
            cwd=_PROJECT_ROOT.parent,
            capture_output=True,
            text=True,
            timeout=180,
        )
        output = proc.stdout + (proc.stderr if proc.returncode != 0 else "")
        if proc.returncode != 0:
            return f"Error: discovery command failed with code {proc.returncode}\n{output}"
        return output
    except subprocess.TimeoutExpired:
        return "Error: Skill-powered discovery timed out after 180 seconds."
    except Exception as e:
        return f"Error: {e}"


def execute_team_quick_search(
    platform: str,
    market: str,
    topic: str,
    max_results: int = 20,
    max_queries: int = 6,
    simulate: bool = False,
    targeting: dict | None = None,
    use_opencli_instagram: bool = False,
    use_ego_browser_fallback: bool = False,
    search_time_budget_sec: float = 45.0,
    progress_callback=None,
) -> dict:
    """Run the bounded free-search workflow used by the team-facing page."""
    from influencer_marketing_system.scripts.team_quickstart import run_team_quick_search

    return run_team_quick_search(
        platform=platform,
        market=market,
        topic=topic,
        max_results=max_results,
        max_queries=max_queries,
        data_root=_DATA_DIR,
        output_dir=_REPORTS_DIR / "team_shortlists",
        simulate=simulate,
        persist_candidates=not simulate,
        targeting=targeting,
        use_opencli_instagram=use_opencli_instagram,
        use_ego_browser_fallback=use_ego_browser_fallback,
        search_time_budget_sec=search_time_budget_sec,
        progress_callback=progress_callback,
    ).to_dict()


def instagram_opencli_installed() -> bool:
    """Return whether the optional local OpenCLI executable is available."""
    from influencer_marketing_system.layer1_collection.sources.instagram_opencli import (
        InstagramOpenCLISource,
    )

    return InstagramOpenCLISource.is_installed()


def ego_browser_installed() -> bool:
    """Return whether the optional EgoLite browser CLI is available."""
    from influencer_marketing_system.layer1_collection.sources.ego_browser_kol_discovery import (
        EgoBrowserKOLDiscoverySource,
    )

    return EgoBrowserKOLDiscoverySource.is_installed()


def load_recent_search_runs(limit: int = 10) -> list[dict]:
    """Load the privacy-safe journal for manually triggered discovery runs."""
    from influencer_marketing_system.shared.search_run_store import SearchRunStore

    store = SearchRunStore(_DATA_DIR)
    store.expire_stale_runs(max_age_seconds=180)
    return store.recent_runs(limit=limit)


def load_search_run(run_id: str) -> dict | None:
    """Load one journal record for the active search result."""
    if not run_id:
        return None
    from influencer_marketing_system.shared.search_run_store import SearchRunStore

    return SearchRunStore(_DATA_DIR).get_run(run_id)


def search_run_ui_state(run_record: dict | None) -> dict[str, object]:
    """Map the persisted run outcome to one unambiguous Streamlit status."""
    run_state = str((run_record or {}).get("status") or "success")
    if run_state == "failed":
        return {
            "label": "Search failed",
            "state": "error",
            "progress_text": "All enabled search sources failed",
            "expanded": True,
        }
    if run_state == "partial":
        return {
            "label": "Search partially complete",
            "state": "complete",
            "progress_text": "Partial shortlist and diagnostics ready",
            "expanded": True,
        }
    if (
        run_state == "success"
        and "candidate_count" in (run_record or {})
        and int((run_record or {}).get("candidate_count") or 0) == 0
    ):
        return {
            "label": "Search complete: no candidates",
            "state": "complete",
            "progress_text": "No matching public creator evidence found",
            "expanded": True,
        }
    return {
        "label": "Search complete",
        "state": "complete",
        "progress_text": "Shortlist and diagnostics ready",
        "expanded": False,
    }


def search_run_display_rows(runs: list[dict]) -> list[dict]:
    """Return a compact operator view without candidate identifiers or local paths."""
    rows = []
    for run in runs:
        comparison = run.get("comparison") or {}
        rows.append(
            {
                "run_id": str(run.get("run_id") or "")[:12],
                "status": run.get("status", ""),
                "platform": run.get("platform", ""),
                "market": run.get("market", ""),
                "topics": run.get("topic_summary", ""),
                "candidates": run.get("candidate_count", 0),
                "filtered": run.get("excluded_count", 0),
                "new": comparison.get("new_count", ""),
                "repeated": comparison.get("repeated_count", ""),
                "missing": comparison.get("missing_count", ""),
                "source": run.get("source_mode", ""),
                "finished_at": run.get("finished_at", ""),
                "error": run.get("error", ""),
            }
        )
    return rows


def render_recent_search_history(limit: int = 10) -> None:
    """Show recent manual searches and comparison counts for team handoff."""
    try:
        runs = load_recent_search_runs(limit=limit)
    except Exception as exc:
        st.warning(f"Search history could not be loaded: {str(exc)[:180]}")
        return
    with st.expander("Recent searches", expanded=False):
        if not runs:
            st.caption("No manual search runs have been recorded yet.")
            return
        st.table(pd.DataFrame(search_run_display_rows(runs)))


def monitor_candidate_review_rows(mentions: list[dict]) -> tuple[list[dict], list[dict]]:
    """Prepare traceable monitor-to-candidate decisions while retaining source indexes."""
    from influencer_marketing_system.shared.monitor_candidate_bridge import convert_monitor_mention

    accepted = []
    rejected = []
    for index, mention in enumerate(mentions):
        decision = convert_monitor_mention(mention)
        if decision.accepted and decision.candidate:
            candidate = dict(decision.candidate)
            candidate["_mention_index"] = index
            candidate["evidence_url"] = _first_link(candidate.get("evidence_links"))
            accepted.append(candidate)
        else:
            rejected.append(
                {
                    "index": index,
                    "reason_code": decision.reason_code,
                    "reason": decision.reason,
                    "evidence_url": _social_text(
                        _social_first_value(mention, ("source_url", "url", "mention_url"), "")
                    ),
                }
            )
    return accepted, rejected


def _repository_artifact_reference(value: str) -> str:
    """Return a repository-relative artifact reference, never a machine-local path."""
    if not value:
        return ""
    path = Path(value)
    try:
        return str(path.resolve().relative_to(_WORKSPACE_ROOT.resolve()))
    except (OSError, ValueError):
        return path.name


_SOCIAL_SOURCE_LABELS = {
    "youtube": "YouTube",
    "reddit": "Reddit",
    "web": "Web",
    "instagram": "Instagram",
    "tiktok": "TikTok",
}
_SOCIAL_SOURCE_ALIASES = {
    "youtube": "youtube",
    "reddit": "reddit",
    "web": "web",
    "web_search": "web",
    "websearch": "web",
    "grounding": "web",
    "instagram": "instagram",
    "tiktok": "tiktok",
    "tik_tok": "tiktok",
}
_SOCIAL_RUN_MODES = {"weekly", "biweekly", "full"}


def _social_source_key(value) -> str:
    key = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return _SOCIAL_SOURCE_ALIASES.get(key, key)


def _social_text(value) -> str:
    return "" if value is None else str(value).strip()


def _social_first_value(data: dict, keys: tuple[str, ...], default=None):
    for key in keys:
        value = data.get(key)
        if value not in (None, ""):
            return value
    return default


def normalize_social_monitor_sources(raw_sources) -> list[dict]:
    """Normalize current and legacy run-summary source shapes for display."""
    if isinstance(raw_sources, dict):
        entries = []
        for source_name, payload in raw_sources.items():
            item = dict(payload) if isinstance(payload, dict) else {"status": payload}
            item.setdefault("source", source_name)
            entries.append(item)
    elif isinstance(raw_sources, list):
        entries = [item for item in raw_sources if isinstance(item, dict)]
    else:
        entries = []

    normalized = []
    for item in entries:
        source_key = _social_source_key(
            _social_first_value(item, ("source", "name", "platform", "id", "source_type"), "")
        )
        if not source_key:
            continue
        normalized.append({
            "key": source_key,
            "label": _SOCIAL_SOURCE_LABELS.get(source_key, source_key.replace("_", " ").title()),
            "attempted": _social_first_value(item, ("attempted", "attempt_count", "attempts", "ran")),
            "status": _social_text(_social_first_value(item, ("status", "state", "result"), "")),
            "fresh_count": _safe_int(_social_first_value(
                item, ("fresh_count", "new_count", "fresh_mentions", "count", "successful_count"), 0
            )),
            "last_success_at": _social_text(_social_first_value(
                item, ("last_success_at", "last_success", "succeeded_at", "updated_at"), ""
            )),
            "error": _social_text(_social_first_value(item, ("error", "failure_reason", "message", "detail"), "")),
        })
    return normalized


def load_social_monitor_summary(path: Path | None = None) -> dict:
    """Load the cross-agent run summary without requiring the collector runtime."""
    summary_path = path or SENTIMENT_RUN_SUMMARY_PATH
    base = {
        "exists": False,
        "source_path": str(summary_path),
        "run_id": "",
        "mode": "",
        "status": "",
        "window_start": "",
        "window_end": "",
        "sources": [],
        "quality_warnings": [],
        "generated_at": "",
        "load_error": "",
    }
    if not summary_path.exists():
        return base
    try:
        data = json.loads(summary_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {**base, "exists": True, "load_error": f"Failed to read {summary_path.name}: {str(exc)[:180]}"}
    if not isinstance(data, dict):
        return {**base, "exists": True, "load_error": f"{summary_path.name} did not contain an object."}

    warnings = _social_first_value(data, ("quality_warnings", "warnings", "data_quality_warnings"), [])
    if not isinstance(warnings, list):
        warnings = [warnings] if warnings else []
    raw_sources = _social_first_value(data, ("sources", "source_status", "source_results"), {})
    return {
        **base,
        "exists": True,
        "run_id": _social_text(_social_first_value(data, ("run_id", "id"), "")),
        "mode": _social_text(_social_first_value(data, ("mode", "phase", "run_mode"), "")),
        "status": _social_text(_social_first_value(data, ("status", "pipeline_status"), "")),
        "window_start": _social_text(_social_first_value(data, ("window_start", "start", "period_start"), "")),
        "window_end": _social_text(_social_first_value(data, ("window_end", "end", "period_end"), "")),
        "sources": normalize_social_monitor_sources(raw_sources),
        "quality_warnings": [_social_text(item) for item in warnings if _social_text(item)],
        "generated_at": _social_text(_social_first_value(data, ("generated_at", "created_at", "updated_at"), "")),
    }


def social_monitor_source_state(source: dict | None) -> str:
    """Map collector status values to the existing compact status-card vocabulary."""
    if not source:
        return "Not reported"
    status = _social_text(source.get("status")).lower()
    if source.get("error") or status in {"failed", "failure", "error", "unavailable", "false"}:
        return "Failed"
    if status in {"ok", "success", "succeeded", "complete", "completed", "ready", "passed", "true"}:
        return "Ready"
    if status in {"skipped", "partial", "warning", "warn", "running"}:
        return "Review"
    if source.get("attempted") is False:
        return "Not reported"
    return "Review" if status or source.get("attempted") is not None else "Not reported"


def social_monitor_source_cards(summary: dict | None) -> list[dict]:
    """Return primary sources plus Instagram/TikTok only when present in the summary."""
    source_map = {source["key"]: source for source in (summary or {}).get("sources", [])}
    keys = ["youtube", "reddit", "web"]
    keys.extend(key for key in ("instagram", "tiktok") if key in source_map)
    cards = []
    for key in keys:
        source = source_map.get(key)
        cards.append({
            "key": key,
            "label": _SOCIAL_SOURCE_LABELS[key],
            "state": social_monitor_source_state(source),
            "attempted": source.get("attempted") if source else None,
            "fresh_count": source.get("fresh_count", 0) if source else 0,
            "last_success_at": source.get("last_success_at", "") if source else "",
            "error": source.get("error", "") if source else "",
        })
    return cards


def social_monitor_fresh_count(summary: dict | None) -> int:
    return sum(_safe_int(source.get("fresh_count")) for source in (summary or {}).get("sources", []))


def load_latest_social_monitor_report(report_type: str, reports_root: Path | None = None) -> dict:
    """Load the newest markdown report for a supported cadence, without generating one."""
    root = reports_root or SENTIMENT_REPORTS_DIR
    report_dir = root / report_type.lower()
    base = {
        "exists": False,
        "report_type": report_type.lower(),
        "path": "",
        "content": "",
        "modified_at": "",
        "load_error": "",
    }
    if not report_dir.exists():
        return base
    candidates = [path for path in report_dir.glob("*.md") if path.is_file()]
    if not candidates:
        return base
    latest = max(candidates, key=lambda path: path.stat().st_mtime)
    try:
        return {
            **base,
            "exists": True,
            "path": str(latest),
            "content": latest.read_text(encoding="utf-8"),
            "modified_at": datetime.fromtimestamp(latest.stat().st_mtime).isoformat(timespec="seconds"),
        }
    except Exception as exc:
        return {**base, "exists": True, "path": str(latest), "load_error": f"Failed to read {latest.name}: {str(exc)[:180]}"}


def load_latest_social_monitor_mentions(
    summary: dict | None = None,
    processed_dir: Path | None = None,
    limit: int = 150,
) -> dict:
    """Load a current-window JSONL file when it can be aligned to the run summary.

    Files that cannot be aligned remain visible as historical context but are never
    presented as current-window evidence.
    """
    root = processed_dir or SENTIMENT_PROCESSED_DIR
    base = {
        "exists": False,
        "path": "",
        "mentions": [],
        "is_current_window": False,
        "scope_note": "",
        "load_error": "",
    }
    if not root.exists():
        return base
    candidates = [path for path in root.glob("*.jsonl") if path.is_file()]
    if not candidates:
        return base
    run_id = _social_text((summary or {}).get("run_id"))
    matching = [path for path in candidates if run_id and run_id in path.name]
    selected = max(matching or candidates, key=lambda path: path.stat().st_mtime)
    parsed = []
    parse_errors = 0
    try:
        for line in selected.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                parse_errors += 1
                continue
            if isinstance(item, dict):
                parsed.append(item)
    except Exception as exc:
        return {**base, "exists": True, "path": str(selected), "load_error": f"Failed to read {selected.name}: {str(exc)[:180]}"}

    window_start = _social_text((summary or {}).get("window_start"))[:10]
    window_end = _social_text((summary or {}).get("window_end"))[:10]
    dated_rows = []
    if window_start and window_end:
        for item in parsed:
            item_date = _social_text(_social_first_value(item, ("collected_at", "published_at", "scored_at"), ""))[:10]
            if item_date and window_start <= item_date <= window_end:
                dated_rows.append(item)

    is_current_window = bool(matching) or bool(dated_rows)
    mentions = dated_rows if dated_rows else (parsed if matching else [])
    if is_current_window:
        scope_note = "Current-window processed evidence."
    elif parsed:
        scope_note = "Latest processed evidence is historical or cannot be aligned to the current run summary."
    else:
        scope_note = "Latest processed file contains no readable mention rows."
    if parse_errors:
        scope_note = f"{scope_note} Skipped {parse_errors} invalid JSONL row(s)."
    return {
        **base,
        "exists": True,
        "path": str(selected),
        "mentions": parsed[:limit] if not is_current_window else mentions[:limit],
        "is_current_window": is_current_window,
        "scope_note": scope_note,
    }


def social_monitor_report_scope(report: dict, summary: dict | None) -> tuple[bool, str]:
    """Only label a report current when its text can be aligned to this run."""
    if not report.get("exists"):
        return False, "No report has been generated for this cadence."
    if report.get("load_error"):
        return False, report["load_error"]
    run_id = _social_text((summary or {}).get("run_id"))
    start = _social_text((summary or {}).get("window_start"))[:10]
    end = _social_text((summary or {}).get("window_end"))[:10]
    content = report.get("content", "")
    aligned = bool(run_id and run_id in content) or bool(start and end and start in content and end in content)
    if aligned:
        return True, "Current window report."
    return False, "Historical or unaligned report context; it is not attributed to the current run window."


def social_monitor_evidence_sections(mentions: list[dict]) -> dict[str, list[dict]]:
    """Group already-processed mentions for review without recomputing sentiment."""
    sections = {"Risks": [], "Competitors": [], "Media / KOL": []}
    for mention in mentions:
        source = _social_source_key(_social_first_value(mention, ("source_type", "source", "platform"), ""))
        topic = _social_text(mention.get("topic")).lower()
        severity = _social_text(mention.get("severity")).lower()
        brands = mention.get("mentioned_brands") or mention.get("competitors") or mention.get("competitor")
        if isinstance(brands, list):
            brands = ", ".join(_social_text(brand) for brand in brands if _social_text(brand))
        row = {
            "Source": _SOCIAL_SOURCE_LABELS.get(source, source.replace("_", " ").title() or "Unknown"),
            "Title": _social_text(mention.get("title")) or "Untitled mention",
            "Excerpt": _social_text(_social_first_value(mention, ("content_excerpt", "excerpt", "summary"), "")),
            "Existing label": _social_text(mention.get("severity")) or _social_text(mention.get("sentiment_label")),
            "Evidence URL": _social_text(_social_first_value(mention, ("source_url", "url", "evidence_url"), "")),
        }
        if severity in {"high", "critical"} or "risk" in topic or "safety" in topic:
            sections["Risks"].append(row)
        if brands or "competitor" in topic:
            row["Competitor"] = _social_text(brands)
            sections["Competitors"].append(row)
        if source in {"youtube", "instagram", "tiktok"} or any(term in topic for term in ("media", "review", "kol", "influencer")):
            sections["Media / KOL"].append(row)
    return sections


def social_monitor_l3_opportunity_rows(l3_data: dict | None) -> list[dict]:
    """Project existing L3 recommendations into a read-only collaboration review view."""
    rows = []
    for item in (l3_data or {}).get("results", []):
        if not isinstance(item, dict):
            continue
        evidence_url = _first_link(item.get("evidence_links")) or _first_link(item.get("evidence_url"))
        target = _social_text(_social_first_value(item, ("recommended_objective", "campaign_objective"), ""))
        collab_type = _social_text(_social_first_value(item, ("suggested_collab_type", "recommended_collab_type"), ""))
        budget = _social_first_value(item, ("estimated_budget_usd", "budget_range_usd", "budget"), "")
        missing = []
        if not evidence_url:
            missing.append("evidence URL")
        if not target:
            missing.append("target")
        if not collab_type:
            missing.append("collaboration approach")
        if budget in (None, ""):
            missing.append("budget")
        readiness = l3_recommendation_readiness(item)
        rows.append({
            "Status": "Ready" if readiness == "Evidence-backed" and not missing else "Needs Review",
            "Creator": _social_text(item.get("name")) or "Unnamed creator",
            "Platform": _social_text(item.get("platform")),
            "Target": target or "-",
            "Collaboration": collab_type or "-",
            "Budget": f"${budget}" if isinstance(budget, (int, float)) else _social_text(budget) or "-",
            "Evidence URL": evidence_url,
            "Missing items": ", ".join(missing) or "-",
        })
    return rows


def social_monitor_empty_state(summary: dict, reports: list[dict], mentions: dict) -> list[str]:
    """Provide explicit, testable empty states before upstream artifacts exist."""
    messages = []
    if not summary.get("exists"):
        messages.append("No run summary yet. Run Weekly, Biweekly, or Full manually to create latest_run_summary.json.")
    elif summary.get("load_error"):
        messages.append(summary["load_error"])
    if not any(report.get("exists") and not report.get("load_error") for report in reports):
        messages.append("No weekly or biweekly report is available yet.")
    if not mentions.get("exists"):
        messages.append("No processed mention JSONL is available yet.")
    elif mentions.get("load_error"):
        messages.append(mentions["load_error"])
    return messages


def run_social_monitor_pipeline(
    mode: str,
    script_path: Path | None = None,
    cwd: Path | None = None,
    timeout: int = 600,
) -> PipelineRunResult:
    """Manually run the sentiment pipeline. This intentionally creates no scheduler."""
    normalized_mode = mode.strip().lower()
    if normalized_mode not in _SOCIAL_RUN_MODES:
        return PipelineRunResult(f"Error: unsupported monitor mode: {mode}", ok=False, returncode=None)
    pipeline_path = script_path or SENTIMENT_PIPELINE_PATH
    if not pipeline_path.exists():
        return PipelineRunResult(f"Error: monitor pipeline not found: {pipeline_path}", ok=False, returncode=None)
    try:
        proc = subprocess.run(
            [sys.executable, str(pipeline_path), normalized_mode],
            cwd=str(cwd or SENTIMENT_MONITOR_ROOT),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        output = (proc.stdout or "") + ((proc.stderr or "") if proc.returncode != 0 else "")
        summary_path = Path(cwd or SENTIMENT_MONITOR_ROOT) / "data" / "processed" / "latest_run_summary.json"
        summary = load_social_monitor_summary(summary_path)
        status = str(summary.get("status") or "").lower() if summary.get("exists") else ""
        if status not in {"success", "partial", "failed"}:
            status = "success" if proc.returncode == 0 else "failed"
        if proc.returncode != 0:
            output = f"Monitor pipeline failed with exit code {proc.returncode}.\n{output}".strip()
        elif status == "partial":
            output = f"Monitor pipeline completed partially. Check source warnings below.\n{output}".strip()
        return PipelineRunResult(
            output,
            ok=proc.returncode == 0 and status != "failed",
            returncode=proc.returncode,
            status=status,
        )
    except subprocess.TimeoutExpired:
        return PipelineRunResult(f"Error: monitor pipeline timed out after {timeout} seconds.", ok=False, returncode=None)
    except Exception as exc:
        return PipelineRunResult(f"Error: {exc}", ok=False, returncode=None)


# ── Pages ─────────────────────────────────────────────────


_LEGACY_PAGE_OPTIONS = (
    "Find KOLs",
    "Overview",
    "Historical Library",
    "Discover New KOLs",
    "Similar Creators",
    "Recommended for Lumos",
    "L1 Collection",
    "L2 Analysis",
    "L3 Outreach",
    "PR & Social Monitor",
)

_WORKFLOW_PAGES = {
    "Find & review": (
        "Find KOLs",
        "Evidence review",
        "Creator library",
    ),
    "Analysis & recommendations": (
        "Overview",
        "Recommendations",
        "Similar creators",
        "L2 evidence analysis",
        "L3 shortlist",
    ),
    "PR & competitor monitor": ("PR & social monitor",),
    "Data & advanced": ("L1 collection",),
}

_WORKFLOW_PAGE_TO_LEGACY = {
    "Find KOLs": "Find KOLs",
    "Evidence review": "Discover New KOLs",
    "Creator library": "Historical Library",
    "Overview": "Overview",
    "Recommendations": "Recommended for Lumos",
    "Similar creators": "Similar Creators",
    "L2 evidence analysis": "L2 Analysis",
    "L3 shortlist": "L3 Outreach",
    "PR & social monitor": "PR & Social Monitor",
    "L1 collection": "L1 Collection",
}


def _selected_dataframe_rows(event) -> list[int]:
    """Read Streamlit dataframe selections across runtime and AppTest shapes."""
    selection = getattr(event, "selection", None)
    if selection is None and isinstance(event, dict):
        selection = event.get("selection", {})
    rows = getattr(selection, "rows", None)
    if rows is None and isinstance(selection, dict):
        rows = selection.get("rows", [])
    return [int(index) for index in (rows or [])]


def select_workflow_page() -> str:
    """Return a task-oriented page while retaining collapsed legacy deep links."""
    with st.sidebar.expander("Direct page access", expanded=False):
        legacy_page = st.radio(
            "Navigation",
            _LEGACY_PAGE_OPTIONS,
            index=None,
            key="legacy_navigation",
            help="Compatibility shortcuts for advanced users and saved testing flows.",
        )

    workflow = st.sidebar.radio(
        "Workflow",
        tuple(_WORKFLOW_PAGES),
        key="workflow_navigation",
    )
    pages = _WORKFLOW_PAGES[workflow]
    if len(pages) == 1:
        selected = pages[0]
    else:
        selected = st.radio(
            "View",
            pages,
            index=0,
            key=f"workflow_view_{workflow.lower().replace(' ', '_').replace('&', 'and')}",
            horizontal=True,
        )
    st.caption(f"Workflow: {workflow}" + (f" | Direct page: {legacy_page}" if legacy_page else ""))
    return legacy_page or _WORKFLOW_PAGE_TO_LEGACY[selected]


def main():
    inject_design_system()
    st.sidebar.markdown("## KOL Workbench")
    st.sidebar.caption("Influencer discovery and evidence review")

    layer = select_workflow_page()

    if layer.startswith("Find"):
        render_find_kols()
    elif layer.startswith("Overview"):
        render_overview()
    elif layer.startswith("Historical"):
        render_historical_library()
    elif layer.startswith("Discover"):
        render_discover_new_kols()
    elif layer.startswith("Similar"):
        render_similar_creators()
    elif layer.startswith("Recommended"):
        render_recommended_for_lumos()
    elif layer.startswith("L1"):
        render_layer1()
    elif layer.startswith("L2"):
        render_layer2()
    elif layer.startswith("L3"):
        render_layer3()
    elif layer.startswith("PR & Social"):
        render_social_monitor()


def render_social_monitor():
    """Render read-only monitoring results and manual pipeline controls."""
    page_header(
        "PR & Social Monitor",
        "Review the latest collector run, current-window evidence, reports, and L3 collaboration opportunities.",
        "Manual runs only",
    )

    summary = load_social_monitor_summary()
    reports = [
        load_latest_social_monitor_report("weekly"),
        load_latest_social_monitor_report("biweekly"),
    ]
    mentions = load_latest_social_monitor_mentions(summary)

    st.subheader("Manual run")
    st.caption("Runs execute the existing local pipeline once. No cron, background schedule, CRM, or account management is created here.")
    run_columns = st.columns(3)
    for column, mode, label in zip(run_columns, ("weekly", "biweekly", "full"), ("Weekly", "Biweekly", "Full")):
        with column:
            if st.button(label, key=f"social-monitor-{mode}", width="stretch"):
                with st.spinner(f"Running {label} monitor pipeline..."):
                    result = run_social_monitor_pipeline(mode)
                if getattr(result, "status", "") == "partial":
                    st.warning(f"{label} pipeline completed partially. Review failed sources before using the report.")
                elif pipeline_run_succeeded(result):
                    st.success(f"{label} pipeline completed. Reload this page to read the new artifacts.")
                else:
                    st.error(str(result) or f"{label} pipeline failed.")
                with st.expander("Pipeline output"):
                    st.code(str(result) or "No command output.")

    empty_messages = social_monitor_empty_state(summary, reports, mentions)
    for message in empty_messages:
        st.info(message)

    st.subheader("Run status")
    if summary.get("exists") and not summary.get("load_error"):
        window = " - ".join(part for part in (summary.get("window_start"), summary.get("window_end")) if part) or "Window not supplied"
        metric_grid([
            ("Current window", window, f"Mode: {summary.get('mode') or 'not supplied'}"),
            ("Fresh mentions", str(social_monitor_fresh_count(summary)), "Sum reported by collectors for this run"),
            ("Run ID", summary.get("run_id") or "Not supplied", f"Generated: {summary.get('generated_at') or 'not supplied'}"),
            ("Sources", str(len(summary.get("sources", []))), "Reported collector sources"),
        ])
        cards = social_monitor_source_cards(summary)
        status_row([
            (
                card["label"],
                f"Fresh {card['fresh_count']} | Last success: {card['last_success_at'] or 'not supplied'}",
                card["state"],
            )
            for card in cards
        ])
        for card in cards:
            with st.expander(f"{card['label']} source details"):
                st.write(f"Attempted: {card['attempted'] if card['attempted'] is not None else 'not supplied'}")
                st.write(f"Fresh mentions: {card['fresh_count']}")
                st.write(f"Last success: {card['last_success_at'] or 'not supplied'}")
                if card["error"]:
                    st.error(f"Failure reason: {card['error']}")
                else:
                    st.caption("No failure reason reported.")
        for warning in summary.get("quality_warnings", []):
            st.warning(f"Quality warning: {warning}")
    elif summary.get("load_error"):
        st.error(summary["load_error"])

    st.subheader("Reports and current-window evidence")
    report_tabs = st.tabs(["Weekly", "Biweekly"])
    for tab, report in zip(report_tabs, reports):
        with tab:
            is_current, scope_message = social_monitor_report_scope(report, summary)
            if not report.get("exists"):
                st.info(scope_message)
            elif report.get("load_error"):
                st.error(scope_message)
            else:
                st.caption(
                    f"{scope_message} File: {_repository_artifact_reference(report['path'])}"
                )
                if not is_current:
                    st.warning("Historical cumulative context only. It does not change the current-window assessment above.")
                st.markdown(report["content"])

    if mentions.get("exists") and mentions.get("is_current_window"):
        st.caption(
            f"{mentions['scope_note']} File: {_repository_artifact_reference(mentions['path'])}"
        )
        st.caption("Evidence labels are read from processed records; this page does not calculate or duplicate sentiment scoring rules.")
        evidence_sections = social_monitor_evidence_sections(mentions.get("mentions", []))
        for section_name, rows in evidence_sections.items():
            st.markdown(f"#### {section_name}")
            if rows:
                evidence_df = pd.DataFrame(rows)
                columns = [column for column in ("Source", "Title", "Competitor", "Excerpt", "Existing label", "Evidence URL") if column in evidence_df.columns]
                st.dataframe(
                    evidence_df[columns],
                    width="stretch",
                    column_config={"Evidence URL": st.column_config.LinkColumn("Evidence URL", display_text="Open")},
                )
            else:
                st.caption(f"No current-window {section_name.lower()} content was supplied.")
    elif mentions.get("exists"):
        st.info(f"{mentions.get('scope_note') or 'Processed evidence cannot be aligned to the current window.'} It is not shown as current evidence.")

    st.subheader("Creator candidates from monitoring")
    monitor_rows = mentions.get("mentions", []) if mentions.get("is_current_window") else []
    candidate_rows, rejected_rows = monitor_candidate_review_rows(monitor_rows)
    if candidate_rows:
        candidate_frame = pd.DataFrame(candidate_rows)
        visible_columns = [
            "name",
            "handle",
            "platform",
            "profile_url",
            "evidence_url",
            "evidence_title",
            "confidence",
            "target_unknown_fields",
        ]
        review_frame = candidate_frame[
            [column for column in visible_columns if column in candidate_frame.columns]
        ]
        candidate_selection = st.dataframe(
            review_frame,
            width="stretch",
            hide_index=True,
            key="monitor_creator_candidate_table",
            on_select="rerun",
            selection_mode="multi-row",
            column_config={
                "profile_url": st.column_config.LinkColumn("Creator profile", display_text="Open"),
                "evidence_url": st.column_config.LinkColumn("Mention evidence", display_text="Open"),
                "confidence": st.column_config.NumberColumn("Confidence", format="%.2f"),
            },
        )
        selected_mentions = [
            monitor_rows[int(candidate_rows[index]["_mention_index"])]
            for index in _selected_dataframe_rows(candidate_selection)
            if 0 <= index < len(candidate_rows)
        ]
        st.caption(
            "Only traceable personal creator accounts with a public mention and profile are eligible. "
            "Audience and demographic fields remain unknown until separately evidenced."
        )
        if st.button(
            "Add selected to evidence review",
            type="primary",
            disabled=not bool(selected_mentions),
        ):
            from influencer_marketing_system.shared.monitor_candidate_bridge import bridge_monitor_mentions

            bridge_result = bridge_monitor_mentions(
                selected_mentions,
                _load_store(),
                source_file=_repository_artifact_reference(mentions.get("path", "")),
            )
            st.success(
                f"Added {bridge_result['accepted_count']} creator(s) to Evidence review. "
                "They are not scored until approved."
            )
    elif mentions.get("is_current_window"):
        st.info("No current-window mentions have enough public author evidence to enter creator review.")
    else:
        st.info("Run the monitor or load an aligned current-window artifact before creating candidates.")

    if rejected_rows:
        with st.expander(f"Excluded monitor mentions ({len(rejected_rows)})", expanded=False):
            st.caption("These records stay in monitoring; they are not silently treated as individual KOLs.")
            st.dataframe(
                pd.DataFrame(rejected_rows),
                width="stretch",
                hide_index=True,
                column_config={
                    "evidence_url": st.column_config.LinkColumn("Evidence", display_text="Open")
                },
            )

    st.subheader("L3 collaboration opportunities")
    l3_data, l3_error = load_saved_l3_data()
    if l3_error:
        st.error(l3_error)
    opportunity_rows = social_monitor_l3_opportunity_rows(l3_data)
    if opportunity_rows:
        opportunity_df = pd.DataFrame(opportunity_rows)
        st.dataframe(
            opportunity_df,
            width="stretch",
            column_config={"Evidence URL": st.column_config.LinkColumn("Evidence URL", display_text="Open")},
        )
    else:
        st.info("No L3 opportunities are available yet. This page is read-only and will show existing L3 recommendations when generated.")


def render_overview():
    page_header(
        "Influencer Operations Command Center",
        "Track creator discovery, evidence quality, scoring confidence, and outreach workflow in one Lumos marketing workspace.",
        "Live local data",
    )

    profiles = load_profiles()
    ranking = load_ranking()
    data_quality = load_data_quality()
    instagram_quality = load_instagram_discovery_quality()
    health = load_pipeline_health()
    render_pipeline_health(health)
    if data_quality.get("load_error"):
        st.warning(data_quality["load_error"])
    if instagram_quality.get("load_error"):
        st.warning(instagram_quality["load_error"])

    metric_grid([
        ("Creator Profiles", str(len(profiles)), "KOL records in the local workspace"),
        ("Platforms", str(profiles["platform"].nunique() if not profiles.empty else 0), "Distinct creator channels"),
        (
            "Known Collabs",
            str(
                sum(str(value).strip().lower() in {"true", "1", "yes", "y"} for value in profiles["is_brand_collab"])
                if not profiles.empty and "is_brand_collab" in profiles.columns
                else 0
            ),
            "Existing Lumos relationship",
        ),
        ("Top Skill Score", f"{ranking[0]['skill_score']:.1f}" if ranking else "-", "Best imported screening score"),
    ])

    metric_grid([
        ("Content Samples", str(data_quality.get("content_metric_count", 0)), "Evidence rows backing L2/L3"),
        ("Creators Covered", str(data_quality.get("covered_creator_count", 0)), "Creators with content evidence"),
        ("Missing Publish Date", f"{data_quality.get('missing_published_at_pct', 0)}%", "Recency confidence signal"),
        ("Low Confidence Rows", str(data_quality.get("low_confidence_count", 0)), "Records requiring review"),
    ])

    saved_l3, l3_load_error = load_saved_l3_data()
    if l3_load_error:
        st.warning(l3_load_error)
    render_trust_coverage_panel(health, data_quality, saved_l3)
    render_last30days_status_panel()

    if instagram_quality:
        metric_grid([
            ("IG Candidates", str(instagram_quality.get("candidate_count", 0)), "Instagram candidates from skill/live discovery"),
            ("IG Missing Followers", f"{instagram_quality.get('missing_followers_ratio', 0) * 100:.0f}%", "Needs enrichment before budget decisions"),
            ("IG Needs Review", str(instagram_quality.get("needs_review_count", 0)), "Manual verification queue"),
            ("IG Sources", str(len(instagram_quality.get("source_breakdown", {}))), "Discovery source diversity"),
        ])

    if SUMMARY_PATH.exists():
        summary = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
        st.caption(f"最近采集时间: {summary.get('collected_at', '—')}")

    # Last analysis
    analysis_path = ANALYSIS_RESULTS_PATH
    if analysis_path.exists():
        try:
            ar = json.loads(analysis_path.read_text(encoding="utf-8"))
            st.caption(f"最近分析时间: {ar.get('analyzed_at', '—')} | 创作者: {len(ar.get('creator_results', []))} 人")
        except Exception:
            pass

    # Data source info
    with st.expander("数据来源与系统信息", expanded=False):
        st.markdown(f"""
        | 项目 | 详情 |
        |------|------|
        | **KOL 数据量** | {len(profiles)} 个创作者 |
        | **数据来源** | KOL_PR/ integrated metrics + master v2 + engagement data |
        | **平台覆盖** | YouTube ({profiles["platform"].str.contains("youtube").sum() if not profiles.empty else 0}) |
        | **内容样本** | {data_quality.get("content_metric_count", 0)} 条 |
        | **数据质量提示** | {", ".join(data_quality.get("quality_flags", [])) if data_quality else "尚无质量摘要"} |
        | **Instagram 候选** | {instagram_quality.get("candidate_count", 0) if instagram_quality else 0} 个 |
        | **Instagram 缺粉丝率** | {round(instagram_quality.get("missing_followers_ratio", 0) * 100, 1) if instagram_quality else 0}% |
        | **备选库** | {"已初始化" if ((_PROJECT_ROOT / "data" / "candidates.db").exists() or (_PROJECT_ROOT.parent / "data" / "candidates.db").exists()) else "待初始化"} |
        """)

    with st.expander("已导入 KOL 完整列表", expanded=False):
        if not profiles.empty:
            st.dataframe(profiles, width="stretch")
        else:
            st.info("尚无数据，前往 L1 页面运行采集。")

    # ── One-click pipeline ──
    st.divider()
    st.markdown('<div class="lm-section-label">Pipeline Control</div>', unsafe_allow_html=True)

    # Check pipeline status
    l1_done = not profiles.empty
    l2_done = ANALYSIS_RESULTS_PATH.exists()
    candidate_db_done = (_PROJECT_ROOT / "data" / "candidates.db").exists() or (_PROJECT_ROOT.parent / "data" / "candidates.db").exists()
    l3_done = OUTREACH_RESULTS_PATH.exists() and candidate_db_done
    profile_count = health.get("creator_profile_count", len(profiles))
    l2_count = health.get("l2_creator_results", 0)
    l3_profiles = health.get("l3_total_profiles_at_generation", health.get("l3_recommendations", 0))

    status_row([
        ("L1 Collection", f"{profile_count} profiles and content evidence", l1_done),
        (
            "L2 Analysis",
            f"{l2_count}/{profile_count} creators scored",
            pipeline_step_status(l2_done, health, ("analysis_results", "content_metrics", "l2")),
        ),
        (
            "L3 Outreach",
            f"{l3_profiles}/{profile_count} profiles at last generation",
            pipeline_step_status(l3_done, health, ("outreach_results", "candidate db", "l3")),
        ),
    ])

    col_b, col_c = st.columns([1, 2])
    with col_b:
        if st.button("Run Full Pipeline", type="primary", width="stretch"):
            with st.spinner("正在运行全流程..."):
                log = []
                try:
                    from influencer_marketing_system.layer1_collection.pipeline import L1Pipeline
                    from influencer_marketing_system.layer2_analysis.pipeline import L2Pipeline
                    from influencer_marketing_system.layer3_outreach.pipeline import L3Pipeline

                    l1_result = L1Pipeline(data_root=_DATA_DIR).run(mode="brand", platforms=["youtube"])
                    if isinstance(l1_result, dict) and "error" in l1_result:
                        log.append(("L1 采集", False, l1_result["error"]))
                    else:
                        log.append(("L1 采集", True, "完成品牌 KOL 导入与内容指标刷新"))

                    if all(ok for _, ok, _ in log):
                        l2_result = L2Pipeline(data_root=_DATA_DIR).run()
                        if "error" in l2_result:
                            log.append(("L2 分析", False, l2_result["error"]))
                        else:
                            log.append(("L2 分析", True, f"完成 {len(l2_result.get('creator_results', []))} 个创作者评分"))

                    if all(ok for _, ok, _ in log):
                        l3_result = L3Pipeline(data_root=_DATA_DIR).run()
                        if "error" in l3_result:
                            log.append(("L3 评估", False, l3_result["error"]))
                        else:
                            log.append(("L3 评估", True, f"备选库 {l3_result.get('candidates_in_db', 0)} 条"))
                except Exception as e3:
                    log.append(("全流程", False, str(e3)[:200]))

                for step, ok, msg in log:
                    icon = "✅" if ok else "❌"
                    st.write(f"{icon} {step}: {msg}")
                if all(ok for _, ok, _ in log):
                    st.success("Pipeline complete. Review L2 and L3 for scored creators and outreach candidates.")
                else:
                    st.error("Pipeline stopped with errors. Review the failed step above before using L2/L3 results.")
                st.rerun()


def render_historical_library():
    page_header(
        "Historical KOL Library",
        "查看已导入的 Lumos 历史创作者资产。这里是 history，不会被新发现候选直接覆盖。",
        "History view",
    )
    profiles = load_historical_library()
    saved_l2, l2_error = load_saved_l2_data()
    l2_by_id = {
        row.get("creator_id", ""): row
        for row in (saved_l2 or {}).get("creator_results", [])
        if row.get("creator_id")
    }
    if l2_error:
        st.warning(l2_error)

    if profiles.empty:
        st.info("历史库暂无数据。可在 L1 Collection 导入或刷新。")
        st.dataframe([], width="stretch")
        return

    display = []
    for row in profiles.to_dict("records"):
        analysis = l2_by_id.get(row.get("creator_id", ""), {})
        evidence_links = analysis.get("evidence_links", row.get("evidence_links", []))
        known_lumos_collab = str(row.get("is_brand_collab", "")).strip().lower() in {"true", "1", "yes", "y"}
        item = {
            "creator_id": row.get("creator_id", ""),
            "name": row.get("name", ""),
            "handle": row.get("handle", ""),
            "platform": row.get("platform", ""),
            "profile_url": row.get("profile_url", ""),
            "followers": row.get("followers", ""),
            "market": row.get("market", ""),
            "content_categories": row.get("content_categories", ""),
            "history_source": row.get("source_file") or row.get("source") or row.get("source_pool", ""),
            "source_query": row.get("source_query", ""),
            "link_status": row.get("link_status", ""),
            "final_url": row.get("final_url", ""),
            "relationship": row.get("brand_relationship", ""),
            "known_lumos_collab": known_lumos_collab,
            "scoring_confidence": analysis.get("scoring_confidence", row.get("confidence", "")),
            "evidence_links": evidence_links,
        }
        display.append(item)

    df = pd.DataFrame(add_context_and_link_columns(display))
    known_count = int(df["known_lumos_collab"].astype(bool).sum()) if "known_lumos_collab" in df.columns else 0
    metric_grid([
        ("Historical Records", str(len(df)), "Imported creator history"),
        ("Known Lumos Collabs", str(known_count), "Existing/previous relationship"),
        ("Platforms", str(df["platform"].nunique() if "platform" in df.columns else 0), "Channels in history"),
        ("Evidence Linked", str((df["evidence_url"] != "").sum()), "Rows with L2 evidence link"),
    ])

    c1, c2 = st.columns(2)
    with c1:
        platforms = sorted([p for p in df.get("platform", pd.Series(dtype=str)).dropna().unique() if p])
        selected_platforms = st.multiselect("平台 / Platform", platforms, default=platforms)
    with c2:
        relationship_filter = st.selectbox("关系 / Relationship", ["全部", "known Lumos collab", "non-collab"])

    filtered = df.copy()
    if selected_platforms:
        filtered = filtered[filtered["platform"].isin(selected_platforms)]
    if relationship_filter == "known Lumos collab":
        filtered = filtered[filtered["known_lumos_collab"] == True]
    elif relationship_filter == "non-collab":
        filtered = filtered[filtered["known_lumos_collab"] == False]

    cols = [
        "name", "profile_url", "evidence_url", "platform", "followers", "market",
        "content_categories", "history_source", "source_query", "link_status",
        "final_url", "relationship", "known_lumos_collab", "scoring_confidence",
    ]
    cols = [c for c in cols if c in filtered.columns]
    st.dataframe(
        filtered[cols],
        width="stretch",
        column_config={
            "profile_url": st.column_config.LinkColumn("主页 / Profile", display_text="打开"),
            "evidence_url": st.column_config.LinkColumn("证据 / Evidence", display_text="打开"),
            "final_url": st.column_config.LinkColumn("最终链接 / Final", display_text="打开"),
            "known_lumos_collab": st.column_config.CheckboxColumn("Lumos history"),
            "scoring_confidence": st.column_config.NumberColumn("置信度", format="%.2f"),
        },
    )


def render_find_kols():
    page_header(
        "Find KOLs",
        "Generate a review-ready YouTube, Instagram or TikTok shortlist from public evidence.",
        "Free search",
    )

    with st.form("team_quick_search_form"):
        c1, c2 = st.columns(2)
        with c1:
            platform_label = st.selectbox("Platform", ["YouTube", "Instagram", "TikTok"])
            market = st.selectbox(
                "Market",
                ["North America", "United States", "Canada", "Europe", "United Kingdom", "Global"],
            )
        with c2:
            topic = st.text_input(
                "Product or creator topics",
                value="smart bike helmet, urban cycling, e-bike safety",
            )
            max_results = st.select_slider("Shortlist size", options=[10, 20, 30, 50], value=20)
        with st.expander("Search depth", expanded=False):
            max_queries = st.select_slider("Public search queries", options=[2, 4, 6, 8, 10, 12], value=4)
            st.caption("Live search returns available partial results after a 45-second time limit.")
            opencli_available = instagram_opencli_installed()
            use_opencli_login = st.toggle(
                "Use local Instagram login (OpenCLI)",
                value=opencli_available,
                disabled=not opencli_available,
                help=(
                    "Only applies when Platform is Instagram. Uses the existing Chrome login "
                    "session for profile and recent-feed signals. No cookies or credentials "
                    "are stored by this project."
                ),
            )
            st.caption(
                "OpenCLI is ready for Instagram; public web remains the fallback."
                if opencli_available
                else "OpenCLI is not installed; Instagram runs will use public web only."
            )
            ego_available = ego_browser_installed()
            use_ego_browser = st.toggle(
                "Use EgoLite browser fallback",
                value=ego_available and platform_label in {"Instagram", "TikTok"},
                disabled=not ego_available or platform_label == "YouTube",
                help=(
                    "When normal public sources return too few profiles, use an isolated real-browser "
                    "session. Login state stays inside EgoLite and is never stored by this project."
                ),
            )
            st.caption(
                "EgoLite will run only after public discovery is insufficient."
                if ego_available
                else "EgoLite is optional and is not installed on this computer."
            )
        with st.expander("Target profile", expanded=False):
            t1, t2, t3 = st.columns(3)
            with t1:
                creator_types = st.multiselect(
                    "Creator type",
                    ["Reviewer", "Commuter", "Athlete", "Coach", "Lifestyle", "Tech"],
                )
                creator_age = st.selectbox(
                    "Creator age",
                    ["Any", "18-24", "25-34", "35-44", "45-54", "55+"],
                    help="Only explicit public text is accepted as age evidence; appearance is never used.",
                )
            with t2:
                audience_age = st.selectbox(
                    "Audience age",
                    ["Any", "18-24", "25-34", "35-44", "45-54", "55+"],
                    help="Public content signals are a proxy, not platform audience analytics.",
                )
                audience_focus = st.selectbox(
                    "Audience focus",
                    ["Any", "Women", "Men", "All genders"],
                )
            with t3:
                content_language = st.selectbox(
                    "Content language",
                    ["Any", "English", "Spanish", "French"],
                )
                audience_interests = st.text_input(
                    "Audience interests",
                    value="",
                    placeholder="urban commuting, e-bike, road safety",
                )
            follower_filter = st.toggle("Limit follower size", value=False)
            follower_range = st.select_slider(
                "Follower range",
                options=[0, 1_000, 5_000, 10_000, 25_000, 50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000],
                value=(10_000, 500_000),
                disabled=not follower_filter,
            )
            targeting_mode = st.radio(
                "Targeting mode",
                options=["Rank all", "Evidence only"],
                index=0,
                horizontal=True,
                help="Evidence only keeps candidates whose selected fields are all supported by public evidence.",
            )
        action_col, demo_col = st.columns([2, 1])
        with action_col:
            run_search = st.form_submit_button("Find KOLs", type="primary", width="stretch")
        with demo_col:
            run_demo = st.form_submit_button("Offline demo", width="stretch")

    if run_search or run_demo:
        action_label = "Searching public sources" if run_search else "Generating offline demo"
        status = st.status(action_label, expanded=True)
        progress = st.progress(10, text="Preparing search criteria")
        status.write(f"Platform: {platform_label} | Market: {market} | Query budget: {max_queries}")

        def update_search_progress(event: dict) -> None:
            completed = max(0, int(event.get("index") or 0))
            total = max(1, int(event.get("total") or max_queries))
            candidate_count = max(0, int(event.get("candidate_count") or 0))
            percent = min(88, 30 + round(58 * completed / total))
            progress.progress(
                percent,
                text=f"Search query {completed}/{total} · {candidate_count} public results processed",
            )

        try:
            progress.progress(30, text="Running bounded discovery and identity checks")
            result = execute_team_quick_search(
                platform=platform_label.lower(),
                market=market,
                topic=topic,
                max_results=int(max_results),
                max_queries=int(max_queries),
                simulate=run_demo,
                use_opencli_instagram=(
                    bool(use_opencli_login) and platform_label == "Instagram" and not run_demo
                ),
                use_ego_browser_fallback=(
                    bool(use_ego_browser)
                    and platform_label in {"Instagram", "TikTok"}
                    and not run_demo
                ),
                search_time_budget_sec=45.0,
                progress_callback=update_search_progress,
                targeting={
                    "creator_types": [value.lower() for value in creator_types],
                    "creator_age_band": "" if creator_age == "Any" else creator_age,
                    "audience_age_band": "" if audience_age == "Any" else audience_age,
                    "audience_focus": (
                        "" if audience_focus == "Any" else audience_focus.lower().replace(" ", "_")
                    ),
                    "audience_interests": audience_interests,
                    "content_language": (
                        "" if content_language == "Any" else content_language.lower()
                    ),
                    "follower_min": follower_range[0] if follower_filter else None,
                    "follower_max": follower_range[1] if follower_filter else None,
                    "mode": "evidence_only" if targeting_mode == "Evidence only" else "rank_all",
                },
            )
        except Exception as exc:
            progress.progress(100, text="Search failed")
            status.update(label="Search failed", state="error", expanded=True)
            st.error(f"Search failed: {str(exc)[:300]}")
        else:
            st.session_state["team_quick_search_result"] = result
            run_record = load_search_run(str(result.get("run_id") or ""))
            completion = search_run_ui_state(run_record)
            candidate_count = len(result.get("rows", []))
            identity_review_count = len(result.get("review_rows", []))
            status.write(
                f"Found {candidate_count} confirmed KOL(s) and "
                f"{identity_review_count} unconfirmed profile(s)."
            )
            progress.progress(100, text=str(completion["progress_text"]))
            status.update(
                label=str(completion["label"]),
                state=str(completion["state"]),
                expanded=bool(completion["expanded"]),
            )

    render_recent_search_history()
    result = st.session_state.get("team_quick_search_result")
    if not result:
        return

    run_record = load_search_run(str(result.get("run_id") or ""))
    if run_record and run_record.get("status") == "partial":
        st.warning("This search completed partially. Use the available candidates, but review failed source diagnostics.")
    elif run_record and run_record.get("status") == "failed":
        st.error(f"This search run failed: {run_record.get('error') or 'source unavailable'}")

    rows = result.get("rows", [])
    review_rows = result.get("review_rows", [])
    excluded_rows = result.get("excluded_rows", [])
    is_demo = result.get("source_mode") == "offline_simulation"
    evidence_count = sum(1 for row in rows if row.get("evidence_type") == "content")
    confirmed_creators = sum(1 for row in rows if row.get("account_type") == "creator")
    targeting = result.get("targeting") or {}
    targeting_active = any(
        bool(targeting.get(field))
        for field in (
            "creator_types",
            "creator_age_band",
            "audience_age_band",
            "audience_focus",
            "audience_interests",
            "content_language",
        )
    ) or targeting.get("follower_min") is not None or targeting.get("follower_max") is not None
    target_matches = sum(
        1 for row in rows if row.get("target_match_status") in {"matched", "partial_match"}
    )
    source_mode = str(result.get("source_mode") or "")
    mode_label = (
        "Demo"
        if is_demo
        else "OpenCLI + public web cache"
        if result.get("from_cache") and "agent_reach_opencli" in source_mode
        else "Cache"
        if result.get("from_cache")
        else "OpenCLI + public web"
        if "agent_reach_opencli" in source_mode
        else "Public web + EgoLite"
        if "ego_browser" in source_mode
        else "Public web"
    )
    cards = [
        ("Confirmed KOLs", str(len(rows)), "Individual creator evidence found"),
        (
            "Target Fit" if targeting_active else "Confirmed Creators",
            str(target_matches if targeting_active else confirmed_creators),
            "Matched or partial public evidence"
            if targeting_active
            else "Public creator evidence found",
        ),
        ("Identity Review", str(len(review_rows)), "Profiles kept outside the KOL shortlist"),
        ("Filtered Non-KOL", str(len(excluded_rows)), "IBD, brand, media or organization"),
    ]
    metric_grid(cards)
    run_label = str(result.get("run_id") or "")[:12]
    st.caption(
        f"Source: {mode_label} · Content evidence: {evidence_count}/{len(rows)} · "
        f"Run: {run_label or 'not recorded'} · No paid API required"
    )
    if "agent_reach_opencli" in source_mode:
        st.caption(
            "Instagram login stays in the local Chrome/OpenCLI session. "
            "Recent-feed rows without canonical URLs are signals only, not content evidence."
        )
    if "ego_browser" in source_mode:
        st.caption(
            "EgoLite fallback used an isolated real-browser session. Browser-derived profiles remain "
            "public-evidence candidates and require the same identity review."
        )

    if is_demo:
        st.warning("Simulation only: all accounts are synthetic and were not added to the candidate pool.")
    if not rows:
        if targeting.get("mode") == "evidence_only":
            constraints = active_targeting_constraints(targeting)
            st.warning(
                "Evidence-only returned no candidates because every selected field requires public support. "
                "Switch to Rank all to keep candidates with unknown fields for manual review."
            )
            if constraints:
                st.caption("Active constraints: " + " | ".join(constraints))
            if review_rows:
                st.caption(
                    f"{len(review_rows)} profile(s) remain in identity review because "
                    "public evidence does not confirm an individual creator."
                )
            if excluded_rows:
                st.caption(
                    f"{len(excluded_rows)} non-KOL or ineligible account(s) were filtered separately below."
                )
        else:
            st.warning(
                "No confirmed KOLs found. Review the unconfirmed profiles below, "
                "broaden the topics, or retry after the public search limit resets."
            )
    elif not is_demo:
        st.info("The primary shortlist excludes classified IBD, brand, media and organization accounts.")
    if targeting_active:
        st.caption(
            "Target ranking uses public evidence only; unknown age or audience fields remain visible as unknown."
        )

    if rows:
        frame = _rows_to_df(rows)
        targeting_columns = (
            [
                "target_match_status",
                "target_match_score",
                "target_evidence_coverage",
                "target_match_reasons",
                "target_unknown_fields",
            ]
            if targeting_active
            else []
        )
        visible_columns = [
            "name",
            "handle",
            "platform",
            "market",
            *targeting_columns,
            "profile_url",
            "evidence_url",
            "evidence_type",
            "followers",
            "confidence",
            "content_categories",
            "account_type",
            "account_type_confidence",
            "kol_eligibility",
            "data_status",
        ]
        st.dataframe(
            frame[[column for column in visible_columns if column in frame.columns]],
            width="stretch",
            hide_index=True,
            column_config={
                "profile_url": st.column_config.LinkColumn("Profile", display_text="Open"),
                "evidence_url": st.column_config.LinkColumn("Evidence", display_text="Open"),
                "confidence": st.column_config.NumberColumn("Confidence", format="%.2f"),
                "account_type_confidence": st.column_config.NumberColumn("Type confidence", format="%.2f"),
                "target_match_score": st.column_config.NumberColumn("Target fit", format="%.1f"),
                "target_evidence_coverage": st.column_config.NumberColumn("Target evidence", format="%.1f%%"),
            },
        )

        download_columns = st.columns(2)
        for column, key, label, mime in (
            (download_columns[0], "csv_path", "Download CSV", "text/csv"),
            (download_columns[1], "tsv_path", "Download TSV", "text/tab-separated-values"),
        ):
            path = Path(result.get(key, ""))
            payload = path.read_bytes() if path.is_file() else b""
            column.download_button(
                label,
                data=payload,
                file_name=path.name or f"kol_shortlist.{key[:3]}",
                mime=mime,
                disabled=not bool(payload),
                width="stretch",
            )

    if review_rows:
        with st.expander(
            f"Unconfirmed profiles requiring identity review ({len(review_rows)})",
            expanded=not bool(rows),
        ):
            st.caption(
                "These profiles matched the topic but lack enough public evidence to confirm "
                "that they are individual creators. They are not included in the KOL export."
            )
            review_frame = _rows_to_df(review_rows)
            review_columns = [
                "name",
                "handle",
                "account_type",
                "account_type_reason",
                "profile_url",
                "evidence_url",
                "evidence_type",
                "followers",
                "target_match_status",
                "target_match_reasons",
            ]
            st.dataframe(
                review_frame[
                    [column for column in review_columns if column in review_frame.columns]
                ],
                width="stretch",
                hide_index=True,
                column_config={
                    "profile_url": st.column_config.LinkColumn("Profile", display_text="Open"),
                    "evidence_url": st.column_config.LinkColumn("Evidence", display_text="Open"),
                },
            )

    if excluded_rows:
        with st.expander(f"Filtered non-KOL accounts ({len(excluded_rows)})", expanded=False):
            st.caption("These rows remain visible for audit and can be routed to channel, PR or brand monitoring workflows.")
            excluded_frame = _rows_to_df(excluded_rows)
            excluded_columns = [
                "name",
                "handle",
                "account_type",
                "account_type_confidence",
                "account_type_reason",
                "profile_url",
                "evidence_url",
            ]
            st.dataframe(
                excluded_frame[[column for column in excluded_columns if column in excluded_frame.columns]],
                width="stretch",
                hide_index=True,
                column_config={
                    "profile_url": st.column_config.LinkColumn("Profile", display_text="Open"),
                    "evidence_url": st.column_config.LinkColumn("Evidence", display_text="Open"),
                    "account_type_confidence": st.column_config.NumberColumn("Type confidence", format="%.2f"),
                },
            )

    warnings = result.get("warnings", [])
    queries = result.get("queries", [])
    if warnings or queries:
        with st.expander("Search diagnostics", expanded=not bool(rows)):
            if queries:
                st.caption(f"Executed {len(queries)} public search quer{'y' if len(queries) == 1 else 'ies'}.")
                st.dataframe(pd.DataFrame({"query": queries}), hide_index=True, width="stretch")
            for warning in warnings:
                st.warning(str(warning))


def render_discover_new_kols():
    page_header(
        "Discover New KOLs",
        "查看公开搜索、skill artifacts、导入文件等来源产生的新候选。Discovery candidates 与 Historical Library 分开展示。",
        "Candidate view",
    )
    flash = st.session_state.pop("discovery_review_flash", "")
    if flash:
        st.success(flash)
    with st.expander("Skill-powered discovery / 调用之前的 KOL skill 能力", expanded=True):
        st.caption(
            "默认先解析 free-channel-prospector/brand-kol 留在 KOL_PR/ 的历史产物；"
            "需要扩量时可打开 live web / Firecrawl 或导入搜索结果文件。"
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            skill_platform = st.selectbox("平台 / Platform", ["instagram", "tiktok"], index=0)
            skill_market = st.text_input("市场 / Market", value="North America")
        with c2:
            skill_max_results = st.number_input("结果上限 / Max results", min_value=5, max_value=300, value=50, step=5)
            skill_search_file = st.text_input(
                "Search results CSV/TSV",
                value="",
                help="可选：title,snippet,url,query 格式，用来把手工/浏览器搜索结果转成候选。",
            )
        with c3:
            skill_live_web = st.checkbox("Run live public-web search", value=False)
            skill_firecrawl = st.checkbox("Use Firecrawl", value=False)
            skill_enrich = st.checkbox("Free IG enrichment", value=False)
        skill_query_text = st.text_area(
            "额外查询 / Extra live queries",
            value="\n".join(LUMOS_DISCOVERY_KEYWORDS[:4]),
            height=90,
            help="每行一个 query；只在 live web / Firecrawl 打开时使用。",
        )
        if st.button("Run Skill-Powered Discovery", type="primary"):
            queries = [line.strip() for line in skill_query_text.splitlines() if line.strip()]
            status = st.status("Running skill-powered discovery", expanded=True)
            progress = st.progress(15, text="Preparing skill artifacts and search inputs")
            status.write(
                f"Platform: {skill_platform} | Market: {skill_market} | Maximum candidates: {int(skill_max_results)}"
            )
            try:
                progress.progress(35, text="Reading artifacts and querying enabled public sources")
                output = run_skill_powered_discovery(
                    platform=skill_platform,
                    market=skill_market,
                    max_results=int(skill_max_results),
                    live_web=skill_live_web,
                    firecrawl=skill_firecrawl,
                    enrich=skill_enrich,
                    search_results_file=skill_search_file,
                    queries=queries if (skill_live_web or skill_firecrawl) else [],
                )
            except Exception as exc:
                output = f"Error: {str(exc)[:300]}"
            progress.progress(100, text="Discovery run finished")
            st.session_state["skill_discovery_output"] = output
            if output.startswith("Error:"):
                status.update(label="Discovery failed", state="error", expanded=True)
                st.error(output[:1000])
            else:
                status.update(label="Discovery complete", state="complete", expanded=False)
                st.session_state["discovery_review_flash"] = (
                    "Discovery complete. Review the evidence table before approving candidates."
                )
                st.rerun()
        if st.session_state.get("skill_discovery_output"):
            with st.expander("Last skill discovery log", expanded=False):
                st.code(st.session_state["skill_discovery_output"][:6000])

    render_last30days_status_panel()

    candidates, load_error = load_discovery_candidates()
    profiles = load_historical_library()
    history_ids = set(profiles["creator_id"].dropna().astype(str)) if not profiles.empty and "creator_id" in profiles.columns else set()
    history_urls = set(
        profiles["profile_url"].dropna().astype(str).str.rstrip("/").str.lower()
    ) if not profiles.empty and "profile_url" in profiles.columns else set()
    instagram_quality = load_instagram_discovery_quality()
    if load_error:
        st.warning(load_error)
    if instagram_quality.get("load_error"):
        st.warning(instagram_quality["load_error"])

    rows = []
    for row in candidates:
        profile_url = str(row.get("profile_url", ""))
        in_history = (
            str(row.get("creator_id", "")) in history_ids
            or profile_url.rstrip("/").lower() in history_urls
        )
        rows.append({
            "creator_id": row.get("creator_id", ""),
            "name": row.get("name", ""),
            "handle": row.get("handle", ""),
            "profile_url": profile_url,
            "evidence_url": _first_link(row.get("evidence_url")) or _first_link(row.get("evidence_links")),
            "platform": row.get("platform", ""),
            "followers": row.get("followers", ""),
            "market": row.get("market", ""),
            "content_categories": row.get("content_categories", ""),
            "account_type": row.get("account_type", "unknown"),
            "account_type_confidence": row.get("account_type_confidence", ""),
            "account_type_reason": row.get("account_type_reason", ""),
            "kol_eligibility": row.get("kol_eligibility", "needs_review"),
            "target_match_status": row.get("target_match_status", ""),
            "target_match_score": row.get("target_match_score", ""),
            "target_evidence_coverage": row.get("target_evidence_coverage", ""),
            "target_match_reasons": row.get("target_match_reasons", ""),
            "target_unknown_fields": row.get("target_unknown_fields", ""),
            "candidate_source": _display_value(row.get("source_query") or row.get("source") or row.get("source_pool", "")),
            "confidence": row.get("confidence", ""),
            "observed_or_inferred": row.get("observed_or_inferred", ""),
            "already_in_history": in_history,
            "library_context": "history+candidate" if in_history else "candidate",
            "review_status": discovery_review_status(row, already_in_history=in_history),
            "review_reason": row.get("review_reason", ""),
            "reviewer": row.get("reviewer", ""),
            "reviewed_at": row.get("reviewed_at", ""),
        })

    review_counts = {
        status: sum(row["review_status"] == status for row in rows)
        for status in ("Pending", "Needs evidence", "Approved", "Rejected")
    }
    metric_grid([
        ("Discovery Candidates", str(len(rows)), "New discovery artifact rows"),
        ("Pending Review", str(review_counts["Pending"]), "Evidence available for a decision"),
        ("Needs Evidence", str(review_counts["Needs evidence"]), "Missing or uncertain public support"),
        ("Approved", str(review_counts["Approved"]), "Already available to analysis"),
    ])
    st.caption(
        "Select candidates, record a review decision, and keep the reason auditable. "
        "Only Approved creators enter L2/L3 scoring inputs."
    )

    if rows:
        df = pd.DataFrame(rows)
        filter_col, source_col = st.columns(2)
        with filter_col:
            review_states = st.multiselect(
                "Review status",
                ["Pending", "Needs evidence", "Approved", "Rejected"],
                default=["Pending", "Needs evidence", "Approved", "Rejected"],
                key="discovery_review_status_filter",
            )
        source_options = sorted([s for s in df["candidate_source"].dropna().unique() if s])
        with source_col:
            selected_sources = st.multiselect("来源 / Source", source_options, default=source_options)
        if review_states:
            df = df[df["review_status"].isin(review_states)]
        else:
            df = df.iloc[0:0]
        if selected_sources:
            df = df[df["candidate_source"].isin(selected_sources)]
        cols = [
            "creator_id", "review_status", "name", "handle", "profile_url", "evidence_url", "platform", "followers", "market",
            "account_type", "kol_eligibility", "account_type_reason",
            "target_match_status", "target_match_score", "target_evidence_coverage",
            "target_match_reasons", "target_unknown_fields",
            "content_categories", "candidate_source", "confidence",
            "observed_or_inferred", "library_context", "already_in_history",
            "review_reason", "reviewer", "reviewed_at",
        ]
        review_frame = df[cols].reset_index(drop=True)
        selection = st.dataframe(
            review_frame,
            width="stretch",
            hide_index=True,
            key="discovery_evidence_review_table",
            on_select="rerun",
            selection_mode="multi-row",
            column_config={
                "creator_id": None,
                "review_status": st.column_config.TextColumn("Review status"),
                "profile_url": st.column_config.LinkColumn("主页 / Profile", display_text="打开"),
                "evidence_url": st.column_config.LinkColumn("证据 / Evidence", display_text="打开"),
                "already_in_history": st.column_config.CheckboxColumn("In history"),
                "confidence": st.column_config.NumberColumn("置信度", format="%.2f"),
            },
        )
        selected_indices = _selected_dataframe_rows(selection)
        selected_records = [
            review_frame.iloc[index].to_dict()
            for index in selected_indices
            if 0 <= index < len(review_frame)
        ]
        selected_ids = [
            str(row["creator_id"])
            for row in selected_records
            if row.get("creator_id")
            and row.get("review_status") != "Approved"
        ]
        decision_label = st.radio(
            "Review decision",
            ["Approve", "Needs evidence", "Reject"],
            index=0,
            key="discovery_review_decision",
            horizontal=True,
        )
        reason = st.text_input(
            "Review reason",
            key="discovery_review_reason",
            placeholder="Required for Needs evidence or Reject",
        )
        reviewer = st.text_input(
            "Reviewer",
            value="team",
            key="discovery_review_reviewer",
        )
        review_status = {
            "Approve": "approved",
            "Needs evidence": "needs_evidence",
            "Reject": "rejected",
        }[decision_label]
        reason_required = review_status in {"needs_evidence", "rejected"}
        if selected_records:
            decision_phrase = {
                "approved": "approved for analysis",
                "needs_evidence": "marked as needing evidence",
                "rejected": "rejected",
            }[review_status]
            st.caption(
                f"Selected {len(selected_records)} row(s); {len(selected_ids)} can be {decision_phrase}."
            )
        action_label = {
            "approved": "Approve selected for L2/L3",
            "needs_evidence": "Mark selected as Needs evidence",
            "rejected": "Reject selected",
        }[review_status]
        if st.button(
            action_label,
            type="primary",
            disabled=not bool(selected_ids) or (reason_required and not reason.strip()),
        ):
            reviewed = _load_store().review_discovery_candidates(
                selected_ids,
                review_status,
                reason=reason,
                reviewer=reviewer,
            )
            if review_status == "approved":
                message = f"Approved {reviewed} creator(s). They are now available in L1, L2 and L3."
            elif review_status == "needs_evidence":
                message = f"Marked {reviewed} creator(s) as Needs evidence."
            else:
                message = f"Rejected {reviewed} creator(s); the decision remains in the audit log."
            st.session_state["discovery_review_flash"] = message
            st.rerun()
    else:
        st.info("暂无 discovery candidates。可在 L1 Collection 选择 Instagram 或导入 search results CSV 生成候选。")
        st.dataframe([], width="stretch")

    with st.expander("Discovery diagnostics / 发现诊断", expanded=False):
        if instagram_quality:
            diagnostics = instagram_quality.get("diagnostics", {})
            warnings = diagnostics.get("warnings", [])
            if warnings:
                st.warning(" | ".join(warnings))
            query_diagnostics = instagram_query_diagnostics_rows(instagram_quality)
            if query_diagnostics:
                st.caption("Query result diagnostics")
                st.dataframe(pd.DataFrame(query_diagnostics), width="stretch")
            examples_csv, examples_error = load_text_file(INSTAGRAM_DISCOVERY_EXAMPLES_CSV_PATH)
            if examples_error:
                st.warning(examples_error)
            st.download_button(
                "Download candidate evidence CSV",
                data=examples_csv,
                file_name="instagram_discovery_candidate_examples.csv",
                mime="text/csv",
                disabled=not bool(examples_csv),
            )
        else:
            st.caption("No discovery quality summary found.")


def _render_lookalike_results(result: dict | None) -> None:
    if not result:
        return
    rows = result.get("rows") or []
    seed = result.get("seed") or {}
    cards = [
        ("Seed", str(seed.get("name") or seed.get("handle") or "Submitted KOL"), str(seed.get("platform") or "")),
        ("Candidates", str(len(rows)), "New public-web recall"),
        ("Search topics", str(len(result.get("topics") or [])), ", ".join(result.get("topics") or [])[:100]),
        ("Source", str(result.get("source_mode") or "public web"), "Evidence review required"),
    ]
    metric_grid(cards)
    warnings = result.get("warnings") or []
    if warnings:
        st.warning(" | ".join(str(value) for value in warnings))
    if not rows:
        st.info("No lookalike candidates passed the current identity and evidence checks.")
        return
    frame = pd.DataFrame(rows)
    visible = [
        "name",
        "handle",
        "platform",
        "market",
        "similarity_score",
        "replacement_score",
        "replacement_basis",
        "similarity_confidence",
        "similarity_reasons",
        "similarity_unknown_fields",
        "followers",
        "profile_url",
        "evidence_url",
        "account_type",
        "kol_eligibility",
    ]
    st.dataframe(
        frame[[column for column in visible if column in frame.columns]],
        width="stretch",
        hide_index=True,
        column_config={
            "profile_url": st.column_config.LinkColumn("Profile", display_text="Open"),
            "evidence_url": st.column_config.LinkColumn("Evidence", display_text="Open"),
            "similarity_score": st.column_config.ProgressColumn(
                "Similarity", min_value=0, max_value=100, format="%.1f"
            ),
            "replacement_score": st.column_config.ProgressColumn(
                "Replacement proxy", min_value=0, max_value=100, format="%.1f"
            ),
            "similarity_confidence": st.column_config.ProgressColumn(
                "Evidence coverage", min_value=0, max_value=1, format="%.2f"
            ),
        },
    )
    st.caption(
        "Similarity and replacement fit are separate. Missing public fields lower evidence coverage and are not scored as poor performance."
    )


def _target_platform_value(label: str, seed_platform: str) -> str:
    return seed_platform if label == "Same as seed" else label.lower()


def _render_external_seed_search() -> None:
    st.subheader("Find lookalikes from a KOL link")
    st.caption("Submit a creator profile. The system builds a public-evidence seed and recalls new candidates.")
    with st.form("external_seed_lookalike_form"):
        seed_url = st.text_input(
            "KOL profile link",
            placeholder="https://www.youtube.com/@creator",
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            market = st.selectbox(
                "Market",
                ["North America", "United States", "Canada", "Europe", "United Kingdom", "Global"],
                key="external_seed_market",
            )
        with c2:
            target_platform = st.selectbox(
                "Target platform",
                ["Same as seed", "YouTube", "Instagram", "TikTok"],
                key="external_seed_platform",
            )
        with c3:
            max_results = st.select_slider(
                "Shortlist size",
                options=[10, 20, 30, 50],
                value=20,
                key="external_seed_size",
            )
        user_topics = st.text_input(
            "What should be similar",
            placeholder="urban cycling reviews, e-bike safety, commuter lifestyle",
            help="Optional when public seed content exposes usable topics. Add terms when Instagram or TikTok evidence is thin.",
        )
        max_queries = st.select_slider(
            "Public search queries",
            options=[4, 6, 8, 10, 12],
            value=6,
            key="external_seed_queries",
        )
        submitted = st.form_submit_button(
            "Find similar KOLs",
            type="primary",
            icon=":material/person_search:",
            width="stretch",
        )
    if submitted:
        if not seed_url.strip():
            st.error("Enter a YouTube, Instagram or TikTok creator profile link.")
        else:
            from influencer_marketing_system.layer1_collection.lookalike_discovery import (
                detect_seed_platform,
                run_lookalike_search,
            )

            try:
                seed_platform = detect_seed_platform(seed_url)
                with st.status("Building seed profile and searching public sources", expanded=True) as status:
                    status.write("Reading public profile and representative content evidence.")
                    result = run_lookalike_search(
                        seed_url=seed_url,
                        target_platform=_target_platform_value(target_platform, seed_platform),
                        market=market,
                        user_topics=user_topics,
                        max_results=int(max_results),
                        max_queries=int(max_queries),
                        data_root=_DATA_DIR,
                        persist_candidates=True,
                    ).to_dict()
                    status.write(f"Ranked {len(result.get('rows') or [])} review candidates.")
                    status.update(label="Lookalike search complete", state="complete", expanded=False)
                st.session_state["external_lookalike_result"] = result
            except Exception as exc:
                st.error(f"Lookalike search failed: {str(exc)[:320]}")
    _render_lookalike_results(st.session_state.get("external_lookalike_result"))


def _review_number(label: str, key: str, *, max_value: float | None = None) -> float | None:
    return st.number_input(
        label,
        min_value=0.0,
        max_value=max_value,
        value=None,
        step=1.0,
        placeholder="Not recorded",
        key=key,
    )


def _render_collaboration_review_form(history: pd.DataFrame) -> None:
    from influencer_marketing_system.shared.collaboration_reviews import CollaborationReviewStore

    with st.expander("Add completed collaboration review", expanded=False):
        if history.empty:
            st.info("Approve at least one creator into the historical library before recording collaboration results.")
            return
        records = history.to_dict("records")
        options = {
            f"{row.get('name') or row.get('handle')} · {row.get('platform')}": row
            for row in records
            if row.get("creator_id")
        }
        with st.form("collaboration_review_form"):
            selected = st.selectbox("Collaborated KOL", list(options), key="review_creator")
            c1, c2, c3 = st.columns(3)
            with c1:
                objective = st.selectbox(
                    "Campaign objective",
                    ["awareness", "review_authority", "conversion", "competitor_audience"],
                )
                campaign_name = st.text_input("Campaign name")
                product = st.text_input("Product")
            with c2:
                market = st.text_input("Market", value=str(options[selected].get("market") or ""))
                collaboration_type = st.selectbox(
                    "Collaboration type",
                    ["product_seeding", "paid_review", "sponsored_content", "ambassador", "other"],
                )
                completed_at = st.date_input("Completed at", value=datetime.now().date())
            with c3:
                primary_metric_name = st.text_input(
                    "Primary metric",
                    placeholder="Views, conversions, qualified engagements",
                )
                actual = _review_number("Actual result", "review_actual")
                target = _review_number("Target result", "review_target")
            m1, m2 = st.columns(2)
            with m1:
                cost_actual = _review_number("Actual cost per result", "review_cost_actual")
                cost_target = _review_number("Target cost per result", "review_cost_target")
                cost_usd = _review_number("Total cost USD", "review_cost_usd")
            with m2:
                content_quality = _review_number("Content quality score", "review_content_quality", max_value=100.0)
                execution = _review_number("Execution score", "review_execution", max_value=100.0)
                brand_fit = _review_number("Brand fit score", "review_brand_fit", max_value=100.0)
            evidence_links = st.text_area(
                "Evidence links",
                placeholder="One public report or content URL per line",
            )
            notes = st.text_area("Review notes")
            compliance_risk = st.checkbox("Compliance or brand-safety risk")
            reviewer = st.text_input("Reviewer", placeholder="KOL team")
            save_review = st.form_submit_button(
                "Score and save review",
                type="primary",
                icon=":material/check_circle:",
            )
        if save_review:
            creator = options[selected]
            try:
                saved = CollaborationReviewStore(_DATA_DIR).upsert_review(
                    {
                        "creator_id": creator.get("creator_id"),
                        "creator_name": creator.get("name"),
                        "platform": creator.get("platform"),
                        "profile_url": creator.get("profile_url"),
                        "campaign_name": campaign_name,
                        "campaign_objective": objective,
                        "product": product,
                        "market": market,
                        "collaboration_type": collaboration_type,
                        "completed_at": completed_at.isoformat(),
                        "cost_usd": cost_usd,
                        "primary_metric_name": primary_metric_name,
                        "primary_metric_actual": actual,
                        "primary_metric_target": target,
                        "cost_per_result_actual": cost_actual,
                        "cost_per_result_target": cost_target,
                        "content_quality_score": content_quality,
                        "execution_score": execution,
                        "brand_fit_score": brand_fit,
                        "compliance_risk": compliance_risk,
                        "evidence_links": evidence_links,
                        "notes": notes,
                        "reviewer": reviewer,
                    }
                )
            except Exception as exc:
                st.error(f"Review could not be saved: {str(exc)[:260]}")
            else:
                st.success(f"Saved collaboration review for {saved.creator_name or saved.creator_id}.")
                st.rerun()


def _quality_member_seed(member, combined: pd.DataFrame):
    from influencer_marketing_system.shared.models import CreatorProfile

    if not combined.empty and "creator_id" in combined.columns:
        matching = combined[combined["creator_id"].astype(str) == member.creator_id]
        if not matching.empty:
            profile = CreatorProfile.from_dict(matching.iloc[0].to_dict())
            profile.account_type = profile.account_type or "creator"
            profile.kol_eligibility = "eligible"
            return profile
    return CreatorProfile(
        creator_id=member.creator_id,
        name=member.creator_name,
        platform=member.platform,
        profile_url=member.profile_url,
        market=member.market,
        content_categories=[value for value in (member.product, member.campaign_objective) if value],
        account_type="creator",
        kol_eligibility="eligible",
        confidence=member.evidence_confidence,
        source="quality_pool",
    )


def _render_quality_pool_search() -> None:
    from influencer_marketing_system.shared.collaboration_reviews import CollaborationReviewStore

    history = load_historical_library()
    _render_collaboration_review_form(history)
    store = CollaborationReviewStore(_DATA_DIR)
    members = store.load_quality_pool()
    st.subheader("Quality pool")
    if not members:
        st.info(
            "No promising or proven creators yet. Add a completed collaboration review with outcome evidence to build the pool."
        )
        return
    pool_rows = [member.__dict__ for member in members]
    st.dataframe(
        pd.DataFrame(pool_rows)[
            [
                "creator_name",
                "platform",
                "campaign_objective",
                "product",
                "market",
                "quality_score",
                "evidence_confidence",
                "collaboration_count",
                "grade",
                "cooldown_until",
            ]
        ],
        width="stretch",
        hide_index=True,
        column_config={
            "quality_score": st.column_config.ProgressColumn("Outcome quality", min_value=0, max_value=100),
            "evidence_confidence": st.column_config.ProgressColumn("Confidence", min_value=0, max_value=1),
        },
    )
    labels = {
        f"{member.creator_name or member.creator_id} · {member.campaign_objective} · {member.grade}": member
        for member in members
    }
    with st.form("quality_pool_lookalike_form"):
        selected_label = st.selectbox("Quality-pool seed", list(labels))
        selected_member = labels[selected_label]
        c1, c2, c3 = st.columns(3)
        with c1:
            target_platform = st.selectbox(
                "Target platform",
                ["Same as seed", "YouTube", "Instagram", "TikTok"],
                key="pool_target_platform",
            )
        with c2:
            market = st.text_input("Target market", value=selected_member.market or "Global")
        with c3:
            max_results = st.select_slider(
                "Shortlist size",
                options=[10, 20, 30, 50],
                value=20,
                key="pool_result_size",
            )
        topics = st.text_input(
            "What should be similar",
            value=selected_member.product,
            placeholder="Product, content style or audience interests",
        )
        exclude_cooldown = st.checkbox(
            "Exclude creators currently in collaboration cooldown",
            value=True,
        )
        run_search = st.form_submit_button(
            "Expand from quality pool",
            type="primary",
            icon=":material/hub:",
            width="stretch",
        )
    if run_search:
        from influencer_marketing_system.layer1_collection.lookalike_discovery import run_lookalike_search

        seed_profile = _quality_member_seed(selected_member, load_combined_creator_pool())
        excluded_ids = {
            member.creator_id
            for member in members
            if exclude_cooldown
            and member.cooldown_until
            and member.cooldown_until >= datetime.now().date().isoformat()
        }
        try:
            with st.status("Expanding from the selected quality-pool seed", expanded=True) as status:
                result = run_lookalike_search(
                    seed_profile=seed_profile,
                    target_platform=_target_platform_value(target_platform, seed_profile.platform),
                    market=market,
                    user_topics=topics,
                    max_results=int(max_results),
                    data_root=_DATA_DIR,
                    persist_candidates=True,
                    excluded_creator_ids=excluded_ids,
                ).to_dict()
                status.write(f"Ranked {len(result.get('rows') or [])} new review candidates.")
                status.update(label="Quality-pool expansion complete", state="complete", expanded=False)
            st.session_state["pool_lookalike_result"] = result
        except Exception as exc:
            st.error(f"Quality-pool expansion failed: {str(exc)[:320]}")
    _render_lookalike_results(st.session_state.get("pool_lookalike_result"))


def _render_existing_pool_similarity() -> None:
    profiles = load_historical_library()
    discovery_candidates, load_error = load_discovery_candidates()
    if load_error:
        st.warning(load_error)
    combined_rows = []
    if not profiles.empty:
        for row in profiles.to_dict("records"):
            item = dict(row)
            item["library_context"] = "history"
            item["source_context"] = row.get("source_query") or row.get("source") or row.get("source_pool", "")
            combined_rows.append(item)
    known_ids = {row.get("creator_id", "") for row in combined_rows}
    for row in discovery_candidates:
        if row.get("creator_id") in known_ids:
            continue
        item = dict(row)
        item["library_context"] = "candidate"
        item["source_context"] = row.get("source_query") or row.get("source") or row.get("source_pool", "")
        combined_rows.append(item)

    if len(combined_rows) < 2:
        st.info("需要至少 2 个历史或候选创作者才能计算相似度。")
        return

    from influencer_marketing_system.shared.models import CreatorProfile as CP
    from influencer_marketing_system.layer3_outreach.recommendation.similarity import (
        calculate_creator_similarity_detail,
    )

    profiles_data = [CP.from_dict(row) for row in combined_rows]
    context = {
        row.get("creator_id", ""): {
            "library_context": row.get("library_context", ""),
            "source_context": row.get("source_context", row.get("source_query", row.get("source", ""))),
            "profile_url": row.get("profile_url", ""),
        }
        for row in combined_rows
        if row.get("creator_id")
    }
    options = {f"{p.name} ({context.get(p.creator_id, {}).get('library_context', '')})": p for p in profiles_data if p.name}
    selected_label = st.selectbox("选择参考创作者 / Reference creator", list(options.keys()))
    min_score = st.slider("最低相似度 / Min similarity", 0.0, 1.0, 0.2, 0.05)
    top_n = st.slider("结果数量 / Results", 3, 25, 10, 1)
    target = options[selected_label]
    similar = []
    for candidate in profiles_data:
        if candidate.creator_id == target.creator_id:
            continue
        detail = calculate_creator_similarity_detail(target, candidate)
        if detail["similarity_score"] / 100 >= min_score:
            similar.append((candidate, detail))
    similar.sort(key=lambda item: (item[1]["rank_score"], item[1]["similarity_score"]), reverse=True)
    similar = similar[:top_n]
    if similar:
        rows = add_context_and_link_columns([
            {
                "creator_id": c.creator_id,
                "creator": c.name,
                "profile_url": c.profile_url,
                "platform": c.platform,
                "followers": c.followers,
                "market": c.market,
                "content_categories": "|".join(c.content_categories or []),
                "similarity": detail["similarity_score"],
                "evidence_coverage": detail["evidence_coverage"],
                "similarity_reasons": "；".join(detail["reasons"]),
                "unknown_fields": "|".join(detail["unknown_dimensions"]),
            }
            for c, detail in similar
        ], context)
        st.dataframe(
            pd.DataFrame(rows),
            width="stretch",
            column_config={
                "profile_url": st.column_config.LinkColumn("主页 / Profile", display_text="打开"),
                "similarity": st.column_config.NumberColumn("相似度", format="%.1f%%"),
                "evidence_coverage": st.column_config.ProgressColumn(
                    "Evidence coverage", min_value=0, max_value=1
                ),
            },
        )
    else:
        st.info("未找到达到当前阈值的相似创作者。")


def render_similar_creators():
    page_header(
        "Lookalike creators",
        "Use a submitted creator or an evidence-backed quality-pool member to discover new KOL candidates.",
        "Seed discovery",
    )
    mode = st.radio(
        "Discovery mode",
        ["KOL link", "Quality pool", "Compare current pool"],
        index=0,
        horizontal=True,
    )
    if mode == "KOL link":
        _render_external_seed_search()
    elif mode == "Quality pool":
        _render_quality_pool_search()
    else:
        _render_existing_pool_similarity()


def render_recommended_for_lumos():
    page_header(
        "Recommended for Lumos",
        "基于 L3 scoring 的 Lumos 推荐视图，保留 source/history/candidate context、profile_url 与 evidence links。",
        "Recommendation view",
    )
    l3, l3_load_error = load_saved_l3_data()
    if l3_load_error:
        st.warning(l3_load_error)
    profiles = load_historical_library()
    discovery_candidates, discovery_error = load_discovery_candidates()
    if discovery_error:
        st.warning(discovery_error)
    context = creator_context_lookup(profiles, discovery_candidates)

    if not l3 or not l3.get("results"):
        st.info("暂无 L3 recommendations。可在 L3 Outreach 运行 Recommendation Engine。")
        st.dataframe([], width="stretch")
        return

    dim_label = st.selectbox("推荐维度 / Objective", list(OBJECTIVE_SORT_FIELDS.keys()), key="recommended_lumos_dim")
    rows = add_context_and_link_columns(sort_recommendations_for_objective(l3["results"], dim_label), context)
    df = pd.DataFrame(rows)
    metric_grid([
        ("Recommendations", str(len(df)), "L3 generated rows"),
        ("P0/P1", str(len([r for r in rows if r.get("priority") in ("P0", "P1")])), "Shortlist"),
        ("History Context", str(len([r for r in rows if r.get("library_context") == "history"])), "Known library rows"),
        ("Candidate Context", str(len([r for r in rows if r.get("library_context") == "candidate"])), "Discovery-only rows"),
    ])
    cols = [
        "recommendation_readiness", "priority", "name", "profile_url", "evidence_url", "library_context", "source_context",
        "platform", "cooperation_score", "recommended_objective", "awareness_score",
        "review_authority_score", "conversion_score", "competitor_audience_score",
        "scoring_confidence", "followers", "suggested_product", "budget_range_usd",
        "suggested_collab_type", "readiness_note", "data_quality_notes",
    ]
    cols = [c for c in cols if c in df.columns]
    st.dataframe(
        df.head(50)[cols],
        width="stretch",
        column_config={
            "recommendation_readiness": st.column_config.TextColumn("Readiness"),
            "readiness_note": st.column_config.TextColumn("Readiness note"),
            "profile_url": st.column_config.LinkColumn("主页 / Profile", display_text="打开"),
            "evidence_url": st.column_config.LinkColumn("证据 / Evidence", display_text="打开"),
            "cooperation_score": st.column_config.NumberColumn("合作分", format="%.1f"),
            "awareness_score": st.column_config.NumberColumn("曝光", format="%.1f"),
            "review_authority_score": st.column_config.NumberColumn("评测", format="%.1f"),
            "conversion_score": st.column_config.NumberColumn("转化", format="%.1f"),
            "competitor_audience_score": st.column_config.NumberColumn("竞品受众", format="%.1f"),
            "scoring_confidence": st.column_config.NumberColumn("置信度", format="%.2f"),
        },
    )
    st.download_button(
        "Export recommendation view CSV",
        data=df.head(50)[cols].to_csv(index=False),
        file_name=f"lumos_recommendations_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        mime="text/csv",
    )
    with st.expander("Top recommendation reasons / 推荐理由", expanded=False):
        for row in rows[:5]:
            st.markdown(f"**{row.get('priority', '')} | {row.get('name', '')}**")
            st.markdown(row.get("recommendation_reason", "—"))


def render_layer1():
    page_header(
        "L1 Creator Collection",
        "Import known KOL assets, refresh content evidence, and apply practical screening filters before analysis.",
        "Collection layer",
    )

    # ── Session state ──
    if "l1_running" not in st.session_state:
        st.session_state.l1_running = False
    if "l1_result" not in st.session_state:
        st.session_state.l1_result = ""
    if "l1_mode" not in st.session_state:
        st.session_state.l1_mode = "brand"
    if "l1_follower_range" not in st.session_state:
        st.session_state.l1_follower_range = (1000, 500000)
    if "l1_er_range" not in st.session_state:
        st.session_state.l1_er_range = (0.0, 20.0)
    if "l1_content_types" not in st.session_state:
        st.session_state.l1_content_types = []
    if "l1_markets" not in st.session_state:
        st.session_state.l1_markets = []
    if "l1_ig_live_max_queries" not in st.session_state:
        st.session_state.l1_ig_live_max_queries = 2
    if "l1_ig_live_max_results" not in st.session_state:
        st.session_state.l1_ig_live_max_results = 20
    if "l1_ig_free_enrich" not in st.session_state:
        st.session_state.l1_ig_free_enrich = False
    if "l1_ig_session_enrich" not in st.session_state:
        st.session_state.l1_ig_session_enrich = False
    if "l1_ig_session_max_profiles" not in st.session_state:
        st.session_state.l1_ig_session_max_profiles = 5
    if "l1_ig_search_results_file" not in st.session_state:
        st.session_state.l1_ig_search_results_file = ""
    if "l1_ig_firecrawl" not in st.session_state:
        st.session_state.l1_ig_firecrawl = False
    if "l1_tt_live_max_queries" not in st.session_state:
        st.session_state.l1_tt_live_max_queries = 2
    if "l1_tt_live_max_results" not in st.session_state:
        st.session_state.l1_tt_live_max_results = 20
    if "l1_tt_search_results_file" not in st.session_state:
        st.session_state.l1_tt_search_results_file = ""
    if "l1_tt_firecrawl" not in st.session_state:
        st.session_state.l1_tt_firecrawl = False

    col1, col2 = st.columns([1, 2])

    with col1:
        st.subheader("Collection setup")
        mode_map = {"品牌KOL": "brand", "竞品KOL": "competitor", "行业KOL": "industry", "全量采集": "full"}
        mode_label = st.selectbox(
            "模式",
            list(mode_map.keys()),
            index=0,
            key="l1_mode_selector",
        )
        st.session_state.l1_mode = mode_map[mode_label]

        selected_platforms = st.multiselect(
            "平台",
            ["YouTube", "Instagram", "TikTok", "Reddit"],
            default=["YouTube"],
            help="选择要采集的社媒平台",
            key="l1_platforms",
        )

        run_clicked = st.button(
            "Start Collection",
            type="primary",
            disabled=st.session_state.l1_running,
        )

    # ── Handle run ──
    if run_clicked:
        st.session_state.l1_running = True
        st.session_state.l1_result = ""
        with col2:
            mode_val = st.session_state.l1_mode
            platforms_str = ",".join([p.lower() for p in selected_platforms])
            with st.spinner(f"正在运行 {mode_label} 采集管道 (平台: {platforms_str})..."):
                output = run_pipeline(
                    mode_val,
                    platforms_str,
                    st.session_state.l1_follower_range,
                    instagram_live_max_queries=st.session_state.l1_ig_live_max_queries,
                    instagram_live_max_results=st.session_state.l1_ig_live_max_results,
                    instagram_enrich=st.session_state.l1_ig_free_enrich,
                    instagram_session_enrich=st.session_state.l1_ig_session_enrich,
                    instagram_session_max_profiles=st.session_state.l1_ig_session_max_profiles,
                    instagram_search_results_file=st.session_state.l1_ig_search_results_file,
                    instagram_firecrawl=st.session_state.l1_ig_firecrawl,
                    tiktok_live_max_queries=st.session_state.l1_tt_live_max_queries,
                    tiktok_live_max_results=st.session_state.l1_tt_live_max_results,
                    tiktok_search_results_file=st.session_state.l1_tt_search_results_file,
                    tiktok_firecrawl=st.session_state.l1_tt_firecrawl,
                )
                st.session_state.l1_result = output
                st.session_state.l1_running = False
            st.rerun()

    # ── Show current data ──
    with col2:
        st.subheader("Screening filters")
        c1, c2 = st.columns(2)
        with c1:
            st.session_state.l1_follower_range = st.slider(
                "粉丝量范围", 0, 5_000_000, st.session_state.l1_follower_range, key="l1_followers")
            st.session_state.l1_er_range = st.slider(
                "互动率范围 (%)", 0.0, 20.0, st.session_state.l1_er_range, key="l1_er")
        with c2:
            st.session_state.l1_content_types = st.multiselect(
                "内容类型", ["Review", "Unboxing", "Comparison", "Lifestyle", "Tutorial"],
                key="l1_content_types_key")
            st.session_state.l1_markets = st.multiselect(
                "市场", ["North America", "Europe", "Global"],
                key="l1_markets_key")
            if "Instagram" in selected_platforms:
                ig_health = load_instagram_session_health()
                st.caption(f"Instagram login state: {ig_health.get('status', 'unknown')} — {ig_health.get('message', '')}")
                st.session_state.l1_ig_live_max_queries = st.number_input(
                    "Instagram live queries",
                    min_value=0,
                    max_value=30,
                    value=st.session_state.l1_ig_live_max_queries,
                    step=1,
                    help="控制免费公开搜索预算；数值越大越慢。",
                )
                st.session_state.l1_ig_live_max_results = st.number_input(
                    "Instagram live candidates",
                    min_value=1,
                    max_value=100,
                    value=st.session_state.l1_ig_live_max_results,
                    step=1,
                    help="保留的公开搜索候选上限。",
                )
                st.session_state.l1_ig_free_enrich = st.checkbox(
                    "Use free Instaloader enrichment",
                    value=st.session_state.l1_ig_free_enrich,
                    help="尝试免费公开资料补全；可能受限流影响。",
                )
                st.session_state.l1_ig_session_enrich = st.checkbox(
                    "Use logged-in session enrichment",
                    value=st.session_state.l1_ig_session_enrich,
                    help="使用专用 Playwright 登录态小批量补全粉丝数。",
                    disabled=ig_health.get("status") != "ready",
                )
                st.session_state.l1_ig_search_results_file = st.text_input(
                    "Search results CSV/TSV",
                    value=st.session_state.l1_ig_search_results_file,
                    help="可选：导入浏览器/搜索引擎整理出的 title,snippet,url,query 文件，补充免费发现池。",
                )
                firecrawl_ready = bool(os.environ.get("FIRECRAWL_API_KEY") or os.environ.get("FIRECRAWL_API_URL"))
                st.session_state.l1_ig_firecrawl = st.checkbox(
                    "Use Firecrawl public-web search",
                    value=st.session_state.l1_ig_firecrawl,
                    help="可选：通过 Firecrawl /v2/search 扩展公开网页证据。支持 FIRECRAWL_API_KEY 或自托管 FIRECRAWL_API_URL。",
                )
                st.caption(
                    "Firecrawl: "
                    + ("configured" if firecrawl_ready else "not configured; run will be skipped with diagnostics")
                )
                st.download_button(
                    "Download search results template",
                    data=instagram_search_results_template_csv(),
                    file_name="instagram_search_results_template.csv",
                    mime="text/csv",
                )
                if st.session_state.l1_ig_session_enrich:
                    st.session_state.l1_ig_session_max_profiles = st.number_input(
                        "Session enrich profiles",
                        min_value=1,
                        max_value=25,
                        value=st.session_state.l1_ig_session_max_profiles,
                        step=1,
                        help="登录态小批量补全上限；建议先从 3-5 个开始。",
                    )
            if "TikTok" in selected_platforms:
                st.caption("TikTok 使用免费公开网页索引发现候选，不需要登录，也不代表 TikTok 站内完整索引。")
                st.session_state.l1_tt_live_max_queries = st.number_input(
                    "TikTok public-web queries",
                    min_value=0,
                    max_value=30,
                    value=st.session_state.l1_tt_live_max_queries,
                    step=1,
                    help="控制免费公开网页搜索预算；数值越大越慢。",
                )
                st.session_state.l1_tt_live_max_results = st.number_input(
                    "TikTok public-web candidates",
                    min_value=1,
                    max_value=100,
                    value=st.session_state.l1_tt_live_max_results,
                    step=1,
                    help="保留的 TikTok 公开网页候选上限。",
                )
                st.session_state.l1_tt_search_results_file = st.text_input(
                    "TikTok search results CSV/TSV",
                    value=st.session_state.l1_tt_search_results_file,
                    help="可选：导入 title,snippet,url,query 文件扩展候选池。",
                )
                firecrawl_ready = bool(os.environ.get("FIRECRAWL_API_KEY") or os.environ.get("FIRECRAWL_API_URL"))
                st.session_state.l1_tt_firecrawl = st.checkbox(
                    "Use Firecrawl for TikTok public-web search",
                    value=st.session_state.l1_tt_firecrawl,
                    help="可选：使用你自己配置的 Firecrawl 云端密钥或自托管服务。",
                )
                st.caption(
                    "Firecrawl: "
                    + ("configured" if firecrawl_ready else "not configured; run will be skipped with diagnostics")
                )
                st.download_button(
                    "Download TikTok search template",
                    data=tiktok_search_results_template_csv(),
                    file_name="tiktok_search_results_template.csv",
                    mime="text/csv",
                )

    st.divider()

    # ── Results ──
    if st.session_state.l1_result:
        if pipeline_run_succeeded(st.session_state.l1_result):
            st.success("Collection complete")
        else:
            st.error("Collection failed")
        with st.expander("Execution log", expanded=False):
            st.code(st.session_state.l1_result[:5000])

    instagram_quality = load_instagram_discovery_quality()
    if instagram_quality:
        with st.expander("Instagram discovery diagnostics", expanded=False):
            diagnostics = instagram_quality.get("diagnostics", {})
            source_attempts = diagnostics.get("source_attempts", {})
            warnings = diagnostics.get("warnings", [])
            search_queries = diagnostics.get("search_queries", [])
            query_diagnostics = instagram_query_diagnostics_rows(instagram_quality)
            candidate_examples = diagnostics.get("candidate_examples", [])
            st.markdown(
                f"""
                | Metric | Value |
                |---|---:|
                | Candidates | {instagram_quality.get("candidate_count", 0)} |
                | Missing followers | {instagram_quality.get("missing_followers_count", 0)} ({instagram_quality.get("missing_followers_ratio", 0) * 100:.1f}%) |
                | Needs review | {instagram_quality.get("needs_review_count", 0)} |
                """
            )
            if source_attempts:
                st.dataframe(pd.DataFrame([
                    {"source": key, **value} for key, value in source_attempts.items()
                ]), width="stretch")
            if warnings:
                st.warning(" | ".join(warnings))
            if search_queries:
                st.caption("Search query audit")
                st.dataframe(pd.DataFrame(search_queries), width="stretch")
            if query_diagnostics:
                st.caption("Query result diagnostics")
                st.dataframe(pd.DataFrame(query_diagnostics), width="stretch")
            if candidate_examples:
                st.caption("Candidate evidence samples")
                st.dataframe(pd.DataFrame(candidate_examples), width="stretch")
            examples_csv, examples_error = load_text_file(INSTAGRAM_DISCOVERY_EXAMPLES_CSV_PATH)
            queries_csv, queries_error = load_text_file(INSTAGRAM_DISCOVERY_QUERIES_CSV_PATH)
            query_diag_csv, query_diag_error = load_text_file(INSTAGRAM_DISCOVERY_QUERY_DIAGNOSTICS_CSV_PATH)
            if examples_error:
                st.warning(examples_error)
            if queries_error:
                st.warning(queries_error)
            if query_diag_error:
                st.warning(query_diag_error)
            download_cols = st.columns(3)
            with download_cols[0]:
                st.download_button(
                    "Download candidate evidence CSV",
                    data=examples_csv,
                    file_name="instagram_discovery_candidate_examples.csv",
                    mime="text/csv",
                    disabled=not bool(examples_csv),
                )
            with download_cols[1]:
                st.download_button(
                    "Download query audit CSV",
                    data=queries_csv,
                    file_name="instagram_discovery_search_queries.csv",
                    mime="text/csv",
                    disabled=not bool(queries_csv),
                )
            with download_cols[2]:
                st.download_button(
                    "Download query diagnostics CSV",
                    data=query_diag_csv,
                    file_name="instagram_discovery_query_diagnostics.csv",
                    mime="text/csv",
                    disabled=not bool(query_diag_csv),
                )

    tiktok_quality = load_tiktok_discovery_quality()
    if tiktok_quality:
        with st.expander("TikTok public-web discovery diagnostics", expanded=False):
            diagnostics = tiktok_quality.get("diagnostics", {})
            source_attempts = diagnostics.get("source_attempts", {})
            warnings = diagnostics.get("warnings", [])
            st.markdown(
                f"""
                | Metric | Value |
                |---|---:|
                | Candidates | {tiktok_quality.get("candidate_count", 0)} |
                | Missing followers | {tiktok_quality.get("missing_followers_count", 0)} ({tiktok_quality.get("missing_followers_ratio", 0) * 100:.1f}%) |
                | Needs review | {tiktok_quality.get("needs_review_count", 0)} |
                """
            )
            if source_attempts:
                st.dataframe(
                    pd.DataFrame([{"source": key, **value} for key, value in source_attempts.items()]),
                    width="stretch",
                )
            if warnings:
                st.warning(" | ".join(warnings))
            query_diagnostics = instagram_query_diagnostics_rows(tiktok_quality)
            if query_diagnostics:
                st.caption("Query result diagnostics")
                st.dataframe(pd.DataFrame(query_diagnostics), width="stretch")
            candidate_examples = diagnostics.get("candidate_examples", [])
            if candidate_examples:
                st.caption("Candidate evidence samples")
                st.dataframe(pd.DataFrame(candidate_examples), width="stretch")
            examples_csv, _ = load_text_file(TIKTOK_DISCOVERY_EXAMPLES_CSV_PATH)
            queries_csv, _ = load_text_file(TIKTOK_DISCOVERY_QUERIES_CSV_PATH)
            query_diag_csv, _ = load_text_file(TIKTOK_DISCOVERY_QUERY_DIAGNOSTICS_CSV_PATH)
            download_cols = st.columns(3)
            with download_cols[0]:
                st.download_button(
                    "Download TikTok evidence CSV",
                    data=examples_csv,
                    file_name="tiktok_discovery_candidate_examples.csv",
                    mime="text/csv",
                    disabled=not bool(examples_csv),
                )
            with download_cols[1]:
                st.download_button(
                    "Download TikTok query audit",
                    data=queries_csv,
                    file_name="tiktok_discovery_search_queries.csv",
                    mime="text/csv",
                    disabled=not bool(queries_csv),
                )
            with download_cols[2]:
                st.download_button(
                    "Download TikTok diagnostics",
                    data=query_diag_csv,
                    file_name="tiktok_discovery_query_diagnostics.csv",
                    mime="text/csv",
                    disabled=not bool(query_diag_csv),
                )

    st.subheader("Collection results")
    profiles = load_profiles()
    if not profiles.empty:
        # Apply local filtering from session state
        follower_min, follower_max = st.session_state.l1_follower_range
        er_min, er_max = st.session_state.l1_er_range
        content_types = st.session_state.l1_content_types
        markets = st.session_state.l1_markets

        filtered = profiles.copy()
        if "followers" in filtered.columns:
            filtered["followers_int"] = pd.to_numeric(filtered["followers"], errors="coerce")
            filtered = filtered[
                (filtered["followers_int"].isna())
                | ((filtered["followers_int"] >= follower_min) & (filtered["followers_int"] <= follower_max))
            ]

        engagement_rates = creator_engagement_rate_map(_load_store().load_content_metrics())
        if "creator_id" in filtered.columns:
            filtered["avg_engagement_rate"] = filtered["creator_id"].map(engagement_rates)
            known_in_range = filtered["avg_engagement_rate"].between(er_min, er_max, inclusive="both")
            keep_unknown = er_min == 0.0 and er_max == 20.0
            filtered = filtered[known_in_range | (filtered["avg_engagement_rate"].isna() & keep_unknown)]

        # Platform filter from L1 platform selection
        if "l1_platforms" in st.session_state and st.session_state.l1_platforms:
            allowed = [p.lower() for p in st.session_state.l1_platforms]
            filtered = filtered[filtered["platform"].str.lower().isin(allowed)]

        # Content type filter
        if content_types and "content_categories" in filtered.columns:
            type_mask = filtered["content_categories"].apply(
                lambda x: any(ct.lower() in str(x).lower() for ct in content_types) if pd.notna(x) else False
            )
            filtered = filtered[type_mask]

        # Market filter
        if markets and "market" in filtered.columns:
            market_mask = filtered["market"].apply(
                lambda x: any(m.lower() in str(x).lower() for m in markets) if pd.notna(x) else False
            )
            filtered = filtered[market_mask]

        r1, r2 = st.columns(2)
        r1.metric("总 KOL 数", len(profiles))
        r2.metric("筛选后", len(filtered))

        display_df = filtered.copy()

        # Select key columns for display
        display_cols = ["creator_id", "name", "handle", "platform", "followers", "content_categories", "profile_url"]
        display_cols = [c for c in display_cols if c in display_df.columns]
        st.dataframe(
            display_df[display_cols],
            width="stretch",
            column_config={
                "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
            },
        )

        # Download
        csv = filtered.to_csv(index=False)
        st.download_button(
            "Download Filtered CSV",
            data=csv,
            file_name=f"kol_profiles_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )
    else:
        st.info("No creator data yet. Start collection to import historical KOL records.")
        st.dataframe([], width="stretch")


def render_layer2():
    page_header(
        "L2 Evidence-Based Analysis",
        "Score creators with content quality, spread, audience fit, confidence, and traceable supporting evidence.",
        "Analysis layer",
    )
    health = load_pipeline_health()
    render_pipeline_health(health, ("analysis_results", "content_metrics", "creator_profiles.tsv", "l2"))

    # ── Session state for L2 ──
    if "l2_ran" not in st.session_state:
        # Auto-load from disk if available
        saved_l2, l2_load_error = load_saved_l2_data()
        if saved_l2:
            st.session_state.l2_data = saved_l2
            st.session_state.l2_ran = True
        else:
            st.session_state.l2_ran = False
            st.session_state.l2_data = None
            if l2_load_error:
                st.warning(l2_load_error)

    profiles = load_profiles()
    ranking = load_ranking()

    # ── Control bar ──
    col1, col2, col3 = st.columns([2, 1, 1])
    with col1:
        st.caption(f"Current data: {len(profiles)} creators | {len(ranking)} imported screening scores")
    with col2:
        btn_label = "Rerun L2 Analysis" if st.session_state.l2_ran else "Run L2 Analysis"
        if st.button(btn_label, type="primary", disabled=profiles.empty):
            with st.spinner("正在运行 5 个分析器..."):
                from influencer_marketing_system.layer2_analysis.pipeline import L2Pipeline
                result = L2Pipeline(data_root=_DATA_DIR).run()
                if "error" in result:
                    st.error(result["error"])
                    st.stop()
                st.session_state.l2_data = {
                    "competitor": result.get("competitor_strategy", {}),
                    "trends": result.get("industry_trends", {}),
                    "creator_results": result.get("creator_results", []),
                    "data_quality": result.get("data_quality", {}),
                }
                st.session_state.l2_ran = True
            st.rerun()

    tab1, tab2, tab3, tab4 = st.tabs(["Creator Matrix", "Competitor View", "Trend Signals", "Report"])

    l2 = st.session_state.l2_data

    with tab1:
        st.subheader("Creator score ranking")
        if l2 and l2.get("creator_results"):
            cr = l2["creator_results"]
            df_cr = pd.DataFrame(cr)
            cols = [
                "name", "platform", "composite_score", "content_quality_score",
                "content_spread_score", "audience_match_score", "skill_score",
                "scoring_confidence", "data_quality_notes",
            ]
            cols = [c for c in cols if c in df_cr.columns]
            st.dataframe(df_cr.head(20)[cols], width="stretch",
                column_config={
                    "composite_score": st.column_config.NumberColumn("综合", format="%.1f"),
                    "content_quality_score": st.column_config.NumberColumn("质量", format="%.1f"),
                    "content_spread_score": st.column_config.NumberColumn("传播", format="%.1f"),
                    "audience_match_score": st.column_config.NumberColumn("受众", format="%.1f"),
                    "skill_score": st.column_config.NumberColumn("Skill", format="%.1f"),
                    "scoring_confidence": st.column_config.NumberColumn("置信度", format="%.2f"),
                })

            with st.expander("Evidence links and data quality", expanded=False):
                evidence_cols = ["name", "evidence_links", "data_quality_notes"]
                evidence_cols = [c for c in evidence_cols if c in df_cr.columns]
                st.dataframe(df_cr.head(20)[evidence_cols], width="stretch")

            if HAS_PLOTLY:
                fig = px.scatter(df_cr.head(100), x="followers", y="composite_score",
                    size="composite_score", color="platform", hover_name="name",
                    labels={"followers": "粉丝量", "composite_score": "综合评分", "platform": "平台"},
                    height=500, title="KOL 矩阵：粉丝量 vs 综合评分")
                st.plotly_chart(fig, width="stretch")

                top10 = df_cr.head(10).copy()
                score_dimensions = [
                    column
                    for column in (
                        "content_quality_score",
                        "content_spread_score",
                        "audience_match_score",
                        "skill_score",
                    )
                    if column in top10.columns
                ]
                dim_fig = px.bar(top10, x="name", y=score_dimensions,
                    title="Top 10 四维评分拆解", labels={"name": "创作者", "value": "评分"},
                    height=400, barmode="group")
                dim_fig.update_layout(xaxis_tickangle=-45, legend_title_text="维度")
                st.plotly_chart(dim_fig, width="stretch")
        elif ranking:
            rank_df = pd.DataFrame(ranking)
            cols = ["name", "platform", "skill_score", "grade", "followers"]
            cols = [c for c in cols if c in rank_df.columns]
            st.dataframe(rank_df.head(20)[cols], width="stretch",
                column_config={"skill_score": st.column_config.NumberColumn(format="%.1f")})
            if HAS_PLOTLY:
                fig = px.bar(rank_df.head(10), x="name", y="skill_score", color="grade",
                    labels={"name": "创作者", "skill_score": "Skill Score"}, height=400)
                fig.update_layout(xaxis_tickangle=-45)
                st.plotly_chart(fig, width="stretch")
        else:
            st.info("Run L2 analysis or import data from L1 first.")

    with tab2:
        st.subheader("Competitor strategy comparison")
        if l2 and l2.get("competitor"):
            comp = l2["competitor"]
            brand_comp = comp.get("brand_comparison", [])
            insights = comp.get("insights", [])
            if brand_comp:
                st.dataframe(pd.DataFrame(brand_comp), width="stretch")
            if insights:
                st.subheader("Key insights")
                for ins in insights:
                    st.markdown(f"- {ins}")
            if brand_comp:
                st.caption(
                    "Competitor comparisons show stored evidence fields only. No synthetic radar scores are generated."
                )
        else:
            st.info("Run L2 analysis to view competitor comparison.")

    with tab3:
        st.subheader("Industry trend signals")
        if l2 and l2.get("trends"):
            trends = l2["trends"]
            col_a, col_b = st.columns(2)
            with col_a:
                st.caption("Platform distribution")
                platforms = trends.get("platform_adoption", {})
                if platforms and HAS_PLOTLY:
                    fig = px.pie(names=list(platforms.keys()), values=list(platforms.values()), height=300)
                    st.plotly_chart(fig, width="stretch")
            with col_b:
                st.caption("Market distribution")
                markets = trends.get("market_distribution", {})
                if markets:
                    st.dataframe(pd.DataFrame({"市场": list(markets.keys()), "数量": list(markets.values())}), width="stretch")
            st.subheader("Category direction distribution")
            topics = trends.get("topic_distribution", {})
            if topics and HAS_PLOTLY:
                fig = px.bar(x=list(topics.keys()), y=list(topics.values()),
                    labels={"x": "品类方向", "y": "关联KOL数"}, height=350)
                st.plotly_chart(fig, width="stretch")
            insights = trends.get("insights", [])
            if insights:
                st.subheader("Trend insights")
                for ins in insights:
                    st.markdown(f"- {ins}")
        else:
            st.info("Run L2 analysis to view trend data.")

    with tab4:
        st.subheader("Generate analysis report")
        st.caption("Standard evidence report with objective scores, evidence coverage, and data-quality notes.")
        if st.button("Generate Report", key="l2_gen_report", type="primary"):
            if not l2:
                st.warning("Run L2 Analysis first to generate report data.")
            else:
                report_md = _generate_report(l2, profiles)
                st.success("Report generated")
                st.download_button("Download Markdown Report", data=report_md,
                    file_name=f"lumos_kol_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md",
                    mime="text/markdown")
                with st.expander("Report preview", expanded=True):
                    st.markdown(report_md[:8000])


def _generate_report(l2: dict, profiles_df: pd.DataFrame) -> str:
    """Generate markdown analysis report."""
    creator_results = l2.get("creator_results", [])
    competitor = l2.get("competitor", {})
    trends = l2.get("trends", {})
    data_quality = l2.get("data_quality", {})
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# Lumos KOL 红人营销分析报告",
        f"\n生成时间：{now}\n",
        "## 1. 执行摘要",
    ]
    if creator_results:
        def known_average(field: str) -> float | None:
            values = []
            for creator in creator_results:
                try:
                    value = creator.get(field)
                    if value is not None:
                        values.append(float(value))
                except (TypeError, ValueError):
                    continue
            return sum(values) / len(values) if values else None

        top = creator_results[0]
        lines.append(f"- 综合评分最高：**{top['name']}** ({top['composite_score']:.1f}分)")
        lines.append(f"- 分析KOL总数：{len(creator_results)} 人")
        averages = {
            "质量": known_average("content_quality_score"),
            "传播": known_average("content_spread_score"),
            "受众": known_average("audience_match_score"),
        }
        lines.append(
            "- " + " | ".join(
                f"均{label}：{value:.1f}" if value is not None else f"均{label}：未知"
                for label, value in averages.items()
            )
        )
    comp_insights = competitor.get("insights", [])
    if comp_insights:
        lines.append("\n## 2. 竞品策略洞察")
        for ins in comp_insights[:5]:
            lines.append(f"- {ins}")
    trend_insights = trends.get("insights", [])
    if trend_insights:
        lines.append("\n## 3. 行业趋势")
        for ins in trend_insights[:5]:
            lines.append(f"- {ins}")
    if creator_results:
        lines.append("\n## 4. Top 10 KOL 综合排行")
        lines.append("\n| 排名 | 创作者 | 平台 | 综合 | 质量 | 传播 | 受众 |")
        lines.append("|------|--------|------|------|------|------|------|")
        for i, c in enumerate(creator_results[:10], 1):
            lines.append(f"| {i} | {c['name']} | {c.get('platform', '')} | "
                f"{c['composite_score']:.1f} | {c.get('content_quality_score', '-')} | "
                f"{c.get('content_spread_score', '-')} | {c.get('audience_match_score', '-')} |")
        target_rows = target_view_rows(creator_results, limit=10)
        if target_rows:
            lines.append("\n## 5. 目标导向推荐视角")
            lines.append("\n| 创作者 | 平台 | 默认目标 | 目标分 | 曝光 | 评测 | 转化 | 竞品受众 |")
            lines.append("|--------|------|----------|--------|------|------|------|----------|")
            for row in target_rows:
                lines.append(
                    f"| {row['name']} | {row.get('platform', '')} | {row['best_target']} | "
                    f"{row['best_target_score']:.1f} | {row['awareness_score']:.1f} | "
                    f"{row['review_authority_score']:.1f} | {row['conversion_score']:.1f} | "
                    f"{row['competitor_audience_score']:.1f} |"
                )
    if data_quality:
        flags = data_quality.get("quality_flags", [])
        flag_text = ", ".join(flags) if flags else "无显著质量标记"
        lines.extend([
            "\n## 6. 数据质量与证据覆盖",
            f"- 内容证据样本：{data_quality.get('content_metric_count', 0)} 条",
            f"- 覆盖创作者：{data_quality.get('covered_creator_count', 0)} 人",
            f"- 缺发布时间：{data_quality.get('missing_published_at_pct', 0)}%",
            f"- 缺观看数：{data_quality.get('missing_views_pct', 0)}%",
            f"- 缺点赞数：{data_quality.get('missing_likes_count', 0)} 条",
            f"- 低置信记录：{data_quality.get('low_confidence_count', 0)} 条",
            f"- 质量标记：{flag_text}",
        ])
    lines.extend(["\n## 7. 行动建议",
        "- 优先触达 Top 10 中未合作过的 KOL",
        "- 按曝光、评测、转化、竞品受众四类目标分拆 shortlist，不要只看综合分",
        "- 对缺观看数、缺发布时间或低置信记录较多的候选，先补证据再报价",
        "- 关注竞品策略雷达图中的薄弱维度，差异化布局",
        "- 加强 TikTok/Instagram 平台覆盖",
        "- 建议每两周运行一次 L2 分析"])
    return "\n".join(lines)


def render_layer3():
    page_header(
        "L3 Outreach Pipeline",
        "Prioritize creators by objective, evidence quality, budget range, and next operational action.",
        "Outreach layer",
    )
    flash = st.session_state.pop("l3_flash", "")
    if flash:
        st.success(flash)
    health = load_pipeline_health()
    render_pipeline_health(health, ("outreach_results", "analysis_results", "creator_profiles.tsv", "candidate db", "l3"))

    # ── Session state ──
    if "l3_ran" not in st.session_state:
        saved_l3, l3_load_error = load_saved_l3_data()
        if saved_l3:
            st.session_state.l3_data = saved_l3
            st.session_state.l3_ran = True
        else:
            st.session_state.l3_ran = False
            if l3_load_error:
                st.warning(l3_load_error)
    if "l3_data" not in st.session_state:
        st.session_state.l3_data = None

    profiles = load_profiles()
    ranking = load_ranking()
    discovery_candidates, discovery_error = load_discovery_candidates()
    if discovery_error:
        st.warning(discovery_error)
    context = creator_context_lookup(profiles, discovery_candidates)

    # Control bar
    col1, col2 = st.columns([2, 1])
    with col1:
        st.caption(f"Data: {len(profiles)} creators | Candidate pool ready for scoring")
    with col2:
        if st.button("Run L3 Recommendation Engine", type="primary", disabled=profiles.empty):
            with st.spinner("正在评分 + 生成推荐..."):
                from influencer_marketing_system.layer3_outreach.pipeline import L3Pipeline
                result = L3Pipeline(data_root=_DATA_DIR).run()
                if "error" in result:
                    st.error(result["error"])
                    st.stop()
                results = result.get("recommendations", result.get("top_recommendations", []))

                st.session_state.l3_data = {
                    "results": results,
                    "db_stats": result.get("db_stats", {}),
                    "data_quality": result.get("data_quality", {}),
                    "shortlist": [r for r in results if r["priority"] in ("P0", "P1")],
                }
                st.session_state.l3_ran = True
            st.rerun()

    l3 = st.session_state.l3_data
    quality_caption = l3_data_quality_caption(l3)
    _, l3_warnings = l3_data_quality_warnings(l3)
    if quality_caption:
        st.caption(quality_caption)
    for warning in l3_warnings:
        st.warning(warning)
    data_quality = load_data_quality()
    if data_quality.get("load_error"):
        st.warning(data_quality["load_error"])
    render_trust_coverage_panel(health, data_quality, l3)

    tab1, tab2 = st.tabs(["Recommendation Engine", "Candidate Pool"])

    with tab1:
        st.subheader("Creator recommendations")
        dim_label = st.selectbox("推荐维度", list(OBJECTIVE_SORT_FIELDS.keys()))

        if l3 and l3.get("results"):
            results = l3["results"]
            st_cfg = {
                "recommendation_readiness": st.column_config.TextColumn("Readiness"),
                "readiness_note": st.column_config.TextColumn("Readiness note"),
                "cooperation_score": st.column_config.NumberColumn("合作分", format="%.1f"),
                "awareness_score": st.column_config.NumberColumn("曝光", format="%.1f"),
                "review_authority_score": st.column_config.NumberColumn("评测", format="%.1f"),
                "conversion_score": st.column_config.NumberColumn("转化", format="%.1f"),
                "competitor_audience_score": st.column_config.NumberColumn("竞品受众", format="%.1f"),
                "estimated_budget_usd": st.column_config.NumberColumn("预算$", format="$%d"),
                "followers": st.column_config.NumberColumn("粉丝", format="%d"),
                "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
                "evidence_url": st.column_config.LinkColumn("证据链接", display_text="打开"),
            }

            display = add_context_and_link_columns(
                sort_recommendations_for_objective(results, dim_label),
                context,
            )

            df_r = pd.DataFrame(display)
            cols = [
                "recommendation_readiness", "priority", "name", "profile_url", "evidence_url", "library_context", "source_context",
                "platform", "cooperation_score", "recommended_objective",
                "awareness_score", "review_authority_score", "conversion_score", "competitor_audience_score",
                "scoring_confidence", "followers", "suggested_product", "budget_range_usd",
                "suggested_collab_type", "readiness_note", "data_quality_notes",
            ]
            cols = [c for c in cols if c in df_r.columns]
            st.dataframe(df_r.head(20)[cols], width="stretch", column_config=st_cfg)
            st.download_button(
                "Export L3 recommendations CSV",
                data=df_r.head(50)[cols].to_csv(index=False),
                file_name=f"l3_recommendations_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
            )

            # Detail view
            st.subheader("Recommendation details")
            for r in display[:5]:
                with st.expander(f"{r['priority']} | {r['name']} ({r['cooperation_score']:.0f}分)", expanded=(r == display[0])):
                    st.markdown(r.get("recommendation_reason", "—"))

            # Stats
            if l3.get("db_stats"):
                stats = l3["db_stats"]
                c1, c2, c3 = st.columns(3)
                c1.metric("备选库总计", stats.get("total", 0))
                p_counts = stats.get("priority_counts", {})
                c2.metric("P0 优先", p_counts.get("P0", 0))
                c3.metric("平均评分", stats.get("avg_score", 0))
        else:
            st.info("Run the L3 recommendation engine to generate candidates.")

    with tab2:
        st.subheader("Outreach candidate pool")
        col1, col2 = st.columns(2)
        with col1:
            status_filter = st.selectbox("状态筛选", ["全部", "candidate", "contacted", "negotiating", "active", "completed", "declined"])
        with col2:
            priority_filter = st.selectbox("优先级筛选", ["全部", "P0", "P1", "P2", "reserve"])

        candidates, db_stats, db_load_error = load_candidate_pool(status_filter, priority_filter)
        if db_load_error:
            st.error(db_load_error)
        else:
            from influencer_marketing_system.layer3_outreach.pool_manager.candidate_db import (
                STATUS_FLOW,
                CandidateDB,
            )
            db = CandidateDB(db_path=_DATA_DIR / "candidates.db")

        if candidates:
            display_candidates = add_context_and_link_columns(with_objective_score_columns(candidates), context)
            df_c = pd.DataFrame(display_candidates)
            cols = [
                "recommendation_readiness", "priority", "name", "profile_url", "evidence_url", "library_context", "source_context",
                "platform", "cooperation_score", "recommended_objective",
                "awareness_score", "review_authority_score", "conversion_score", "competitor_audience_score",
                "outreach_status", "suggested_product", "budget_range_usd", "next_action",
                "owner", "campaign_objective", "readiness_note", "data_quality_notes",
            ]
            cols = [c for c in cols if c in df_c.columns]
            st.dataframe(df_c[cols], width="stretch",
                column_config={
                    "recommendation_readiness": st.column_config.TextColumn("Readiness"),
                    "cooperation_score": st.column_config.NumberColumn("评分", format="%.1f"),
                    "awareness_score": st.column_config.NumberColumn("曝光", format="%.1f"),
                    "review_authority_score": st.column_config.NumberColumn("评测", format="%.1f"),
                    "conversion_score": st.column_config.NumberColumn("转化", format="%.1f"),
                    "competitor_audience_score": st.column_config.NumberColumn("竞品受众", format="%.1f"),
                    "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
                    "evidence_url": st.column_config.LinkColumn("证据链接", display_text="打开"),
                })

            from influencer_marketing_system.shared.exporter import CANDIDATE_EXPORT_FIELDS, prepare_candidate_export_rows

            export_rows = prepare_candidate_export_rows(display_candidates)
            for source, export_row in zip(display_candidates, export_rows):
                export_row["recommendation_readiness"] = source.get("recommendation_readiness", "")
                export_row["readiness_note"] = source.get("readiness_note", "")
            export_fields = CANDIDATE_EXPORT_FIELDS + ["recommendation_readiness", "readiness_note"]
            csv = pd.DataFrame(export_rows).reindex(columns=export_fields).to_csv(index=False)
            st.download_button("Export Candidate Pool CSV", data=csv,
                file_name=f"outreach_candidates_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv")

            # Status update
            st.divider()
            st.subheader("Status update")
            candidates_by_id = {str(candidate["creator_id"]): candidate for candidate in candidates}
            selected_id = st.selectbox(
                "选择创作者",
                list(candidates_by_id),
                format_func=lambda creator_id: " · ".join(
                    value
                    for value in (
                        str(candidates_by_id[creator_id].get("name") or creator_id),
                        str(candidates_by_id[creator_id].get("platform") or ""),
                        str(candidates_by_id[creator_id].get("handle") or creator_id),
                    )
                    if value
                ),
            )
            selected_ops = candidates_by_id[selected_id]
            current_status = str(selected_ops.get("outreach_status") or "candidate")
            allowed_statuses = STATUS_FLOW.get(current_status, [])
            new_status = st.selectbox(
                "新状态",
                allowed_statuses or ["No valid transition"],
                disabled=not bool(allowed_statuses),
            )
            if st.button("Update Status", disabled=not bool(allowed_statuses)):
                ok = db.update_status(
                    selected_ops["creator_id"],
                    new_status,
                    f"Updated via UI at {datetime.now().isoformat()}",
                )
                if ok:
                    st.session_state["l3_flash"] = (
                        f"Updated {selected_ops.get('name') or selected_id} to {new_status}."
                    )
                    st.rerun()
                else:
                    st.error("状态流转不合法或候选人不存在")

            history_rows = format_status_history_rows(db.history(selected_ops["creator_id"]))
            with st.expander("Status history", expanded=bool(history_rows)):
                if history_rows:
                    st.dataframe(history_rows, width="stretch")
                else:
                    st.caption("No status changes recorded yet.")

            st.divider()
            st.subheader("Campaign operations")
            c1, c2 = st.columns(2)
            with c1:
                ops_owner = st.text_input("负责人", value=selected_ops.get("owner") or "")
                ops_campaign = st.text_input("Campaign", value=selected_ops.get("campaign_name") or "")
                ops_objective = st.selectbox(
                    "目标",
                    ["", "awareness", "review_authority", "conversion", "competitor_audience"],
                    index=["", "awareness", "review_authority", "conversion", "competitor_audience"].index(
                        selected_ops.get("campaign_objective")
                        if selected_ops.get("campaign_objective") in {"awareness", "review_authority", "conversion", "competitor_audience"}
                        else ""
                    ),
                )
            with c2:
                ops_quote = st.number_input(
                    "报价 USD",
                    min_value=0,
                    value=int(selected_ops.get("quoted_price_usd") or 0),
                    step=50,
                )
                ops_next = st.text_input("下一步动作", value=selected_ops.get("next_action") or "")
                ops_metrics = st.text_input("复盘指标", value=selected_ops.get("review_metrics") or "")
            ops_notes = st.text_area("备注", value=selected_ops.get("notes") or "", height=90)
            if st.button("Save Campaign Fields"):
                ok = db.update_operations(
                    selected_ops["creator_id"],
                    {
                        "owner": ops_owner,
                        "campaign_name": ops_campaign,
                        "campaign_objective": ops_objective,
                        "quoted_price_usd": ops_quote if ops_quote else None,
                        "next_action": ops_next,
                        "review_metrics": ops_metrics,
                        "notes": ops_notes,
                    },
                )
                if ok:
                    st.session_state["l3_flash"] = "Campaign fields saved."
                    st.rerun()
                else:
                    st.error("保存失败：候选人不存在或字段无效")
        elif l3 and l3.get("results"):
            l3_candidates = l3["results"]
            df_c2 = pd.DataFrame(add_context_and_link_columns(with_objective_score_columns(l3_candidates), context))
            cols = [
                "recommendation_readiness", "priority", "name", "profile_url", "evidence_url", "library_context", "source_context",
                "platform", "cooperation_score", "recommended_objective",
                "awareness_score", "review_authority_score", "conversion_score", "competitor_audience_score",
                "suggested_product", "budget_range_usd", "readiness_note",
            ]
            cols = [c for c in cols if c in df_c2.columns]
            st.dataframe(
                df_c2.head(50)[cols],
                width="stretch",
                column_config={
                    "recommendation_readiness": st.column_config.TextColumn("Readiness"),
                    "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
                    "evidence_url": st.column_config.LinkColumn("证据链接", display_text="打开"),
                },
            )
        else:
            st.info("No candidates yet. Run the L3 recommendation engine first.")

    # Similarity search
    st.divider()
    st.subheader("Similar creator search")
    sel_creator = st.selectbox("选择目标创作者", profiles["name"].tolist() if not profiles.empty else [])
    if st.button("Search Similar Creators", disabled=not sel_creator):
        with st.spinner("计算相似度..."):
            from influencer_marketing_system.shared.models import CreatorProfile as CP
            from influencer_marketing_system.layer3_outreach.recommendation.similarity import find_similar_creators
            profiles_data = [CP.from_dict(p) for p in profiles.to_dict("records")]
            target = next((p for p in profiles_data if p.name == sel_creator), None)
            if target:
                similar = find_similar_creators(target, profiles_data, top_n=10)
                if similar:
                    sim_data = [
                        {
                            "creator": c.name,
                            "profile_url": c.profile_url,
                            "platform": c.platform,
                            "library_context": context.get(c.creator_id, {}).get("library_context", ""),
                            "source_context": context.get(c.creator_id, {}).get("source_context", ""),
                            "similarity": f"{s*100:.0f}%",
                        }
                        for c, s in similar
                    ]
                    st.dataframe(
                        pd.DataFrame(sim_data),
                        width="stretch",
                        column_config={
                            "profile_url": st.column_config.LinkColumn("主页链接", display_text="打开"),
                        },
                    )
                else:
                    st.info("未找到相似创作者")


if __name__ == "__main__":
    main()

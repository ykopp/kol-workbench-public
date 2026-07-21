# Lumos Influencer Marketing System Runbook

This runbook covers the current L1 -> L2 -> L3 workflow, free Instagram/TikTok public-web discovery, and the artifacts to inspect before using results for outreach decisions.

## Quick Start

Run all commands from the cloned repository root:

```bash
cd lumos-kol-workbench-public
```

Install dependencies when needed:

```bash
python -m pip install -r requirements.txt
python scripts/bootstrap_demo_data.py
```

Run the default YouTube/KOL_PR pipeline:

```bash
python3 -m influencer_marketing_system --mode brand --platforms youtube
python3 -m influencer_marketing_system.layer2_analysis.pipeline
python3 -m influencer_marketing_system.layer3_outreach.pipeline
```

Run tests:

```bash
python3 -m pytest -q influencer_marketing_system/tests
```

## Team Updates

Close the running app before updating. Existing Git clones can update once with:

```bash
git pull --ff-only origin main
```

After that, macOS users can double-click `update.command`, and Windows users can
double-click `update_windows.bat`. Both wrappers run `scripts/update_workbench.py`,
which requires a clean `main` checkout and performs only a fast-forward merge from
`origin/main`. Ignored local runtime data remains untouched. A ZIP download must be
replaced with a proper Git clone before one-click updates can work.

## Data Roots

By default, the system writes to:

```text
influencer_marketing_system/data
```

Use a temporary data root for safe validation:

```bash
tmpdir=$(mktemp -d)
python3 -m influencer_marketing_system --mode brand --platforms youtube --data-root "$tmpdir"
python3 -m influencer_marketing_system.layer2_analysis.pipeline --data-root "$tmpdir"
python3 -m influencer_marketing_system.layer3_outreach.pipeline --data-root "$tmpdir"
```

## Layer 1 Collection

Brand mode imports existing KOL_PR assets and refreshes content metrics:

```bash
python3 -m influencer_marketing_system --mode brand --platforms youtube
```

Follower filters keep unknown follower counts for review:

```bash
python3 -m influencer_marketing_system --mode brand --platforms youtube --follower-min 10000 --follower-max 50000
```

Key L1 artifacts:

```text
data/processed/creator_profiles.tsv
data/processed/creator_ranking.json
data/raw/collection_summary.json
data/raw/content_metrics.jsonl
data/raw/data_quality_summary.json
```

## Instagram Free Discovery

The current free Instagram path is not full Instagram internal search. It combines:

- prior KOL_PR/skill artifacts
- public web search seeds
- optional external search result CSV/TSV imports
- optional Instaloader enrichment
- optional logged-in Playwright session enrichment

Run public web discovery inside L1:

```bash
python3 -m influencer_marketing_system \
  --mode brand \
  --platforms instagram \
  --instagram-live-max-queries 12 \
  --instagram-live-max-results 40
```

Import external search results from Atlas, browser work, Google, Bing, or another free search source:

```bash
python3 -m influencer_marketing_system \
  --mode brand \
  --platforms instagram \
  --instagram-live-max-queries 0 \
  --instagram-search-results-file /path/to/instagram_search_results.csv
```

The import file must contain these columns:

```csv
title,snippet,url,query
"North America bike commuter","Urban cycling creator with helmet review posts","https://www.instagram.com/example_creator/","site:instagram.com bike commuter helmet"
```

If columns are missing, L1 writes an error into Instagram diagnostics instead of silently importing zero candidates.

Standalone discovery is also available:

```bash
python3 -m influencer_marketing_system.scripts.discover_kol_candidates \
  --platform instagram \
  --market "North America" \
  --max-results 100 \
  --live-web \
  --search-results-file /path/to/instagram_search_results.csv
```

### Optional Firecrawl Search

Firecrawl can be used as an optional public-web search and scrape layer. It does
not provide a complete Instagram database, but it can improve evidence coverage
for pages that public search can reach.

Cloud mode:

```bash
export FIRECRAWL_API_KEY=fc-YOUR-KEY
python3 -m influencer_marketing_system --mode brand --platforms instagram --instagram-firecrawl
```

Self-host mode:

```bash
export FIRECRAWL_API_URL=http://localhost:3002
python3 -m influencer_marketing_system.scripts.discover_kol_candidates \
  --platform instagram \
  --market "North America" \
  --max-results 100 \
  --firecrawl
```

If neither `FIRECRAWL_API_KEY` nor `FIRECRAWL_API_URL` is set, the Firecrawl
step is skipped and recorded in diagnostics instead of failing the L1 run.

## Instagram Diagnostics

Inspect these files after any Instagram run:

```text
data/raw/instagram_discovery_quality_summary.json
data/raw/instagram_discovery_diagnostics.json
data/raw/instagram_discovery_candidate_examples.csv
data/raw/instagram_discovery_search_queries.csv
data/raw/instagram_discovery_query_diagnostics.csv
```

Use `instagram_discovery_query_diagnostics.csv` to explain low candidate counts:

- `search_result_count`: search results found for the query
- `candidate_key_count`: usable candidate handles parsed from those results
- `status`: query status
- `error`: search or parser error, if any

## TikTok Public-Web Discovery

TikTok uses the same evidence-bound discovery model: free public search, optional
search-result imports, and optional Firecrawl. It does not access TikTok's private
or complete internal index and does not require a logged-in browser profile.

```bash
python3 -m influencer_marketing_system \
  --mode brand \
  --platforms tiktok \
  --tiktok-live-max-queries 12 \
  --tiktok-live-max-results 40
```

Optional import and Firecrawl examples:

```bash
python3 -m influencer_marketing_system \
  --mode brand \
  --platforms tiktok \
  --tiktok-live-max-queries 0 \
  --tiktok-search-results-file ./tiktok_search_results.csv

python3 -m influencer_marketing_system \
  --mode brand \
  --platforms tiktok \
  --tiktok-firecrawl
```

TikTok runs write the corresponding `tiktok_discovery_*` JSON and CSV artifacts
under `data/raw/`, including per-query hit counts and candidate evidence samples.

## Layer 2 Analysis

Run L2 after L1:

```bash
python3 -m influencer_marketing_system.layer2_analysis.pipeline
```

L2 writes:

```text
data/processed/analysis_results.json
```

Each `creator_results` row should include:

```text
content_quality_score
content_spread_score
audience_match_score
skill_score
composite_score
score_detail
scoring_confidence
evidence_links
data_quality_notes
```

## Layer 3 Outreach

Run L3 after L2:

```bash
python3 -m influencer_marketing_system.layer3_outreach.pipeline
```

L3 writes:

```text
data/processed/outreach_results.json
data/processed/outreach_shortlist.json
data/candidates.db
```

L3 recommendation rows include objective scores for:

```text
awareness
review_authority
conversion
competitor_audience
```

The candidate DB preserves contacted/active outreach records. Generated candidates still in `candidate` status are cleaned up if they are no longer part of the latest L3 run.

## Streamlit App

Run the app:

```bash
streamlit run influencer_marketing_system/app.py
```

The `Find KOLs` page supports an optional `Target profile`:

- creator type and explicit public creator age
- audience-age and gender-focus content proxies
- audience interests and content language
- follower range
- `Rank all` or strict `Evidence only` handling

Use `Rank all` for discovery. Missing age, audience, language, or follower evidence
stays visible in `target_unknown_fields`; it is not scored as poor performance.
Use `Evidence only` only when a smaller fully evidenced shortlist is required.

CLI example:

```bash
python3 -m influencer_marketing_system.scripts.team_quickstart \
  --platform instagram \
  --market "North America" \
  --topic "urban cycling, e-bike safety" \
  --creator-type commuter \
  --audience-interests "urban commuting,e-bike" \
  --content-language english \
  --follower-min 10000 \
  --follower-max 250000 \
  --targeting-mode rank_all
```

Targeting fields are included in the cache key, diagnostics JSON, CSV/TSV exports,
and persisted discovery candidates. Creator age is never inferred from appearance;
audience targeting remains a public-content proxy until platform analytics or
creator media-kit evidence is added.

Useful UI checks:

- Overview: content data quality and social discovery quality
- L1: Instagram/TikTok search budgets, external CSV/TSV imports, template downloads, diagnostics downloads
- L2: confidence, evidence links, data quality notes
- L3: objective-specific ranking, candidate status workflow, campaign operations, status history

## Decision Rules

Do not treat low-confidence records as poor-performing creators. Missing views, missing likes, missing publish dates, and unknown recency are data quality issues first.

Before outreach decisions, confirm:

- L2 `analysis_results.json` exists and loads without errors
- L3 `outreach_results.json` includes `data_quality`
- L3 `analysis_coverage_ratio` is near 1.0
- candidate evidence links exist for priority candidates
- Instagram/TikTok candidates without followers/content evidence are marked for manual review

## Regression Checklist

Use this checklist before relying on a run:

```bash
python3 -m compileall -q influencer_marketing_system
python3 -m pytest -q influencer_marketing_system/tests
```

For a temp-root end-to-end check:

```bash
tmpdir=$(mktemp -d)
python3 -m influencer_marketing_system --mode brand --platforms youtube --data-root "$tmpdir"
python3 -m influencer_marketing_system.layer2_analysis.pipeline --data-root "$tmpdir"
python3 -m influencer_marketing_system.layer3_outreach.pipeline --data-root "$tmpdir"
python3 -m influencer_marketing_system.scripts.health_check --data-root "$tmpdir"
test -f "$tmpdir/processed/analysis_results.json"
test -f "$tmpdir/processed/outreach_results.json"
test -f "$tmpdir/candidates.db"
```

Check the real data directory:

```bash
python3 -m influencer_marketing_system.scripts.health_check
python3 -m influencer_marketing_system.scripts.health_check --json
```

Optional last30days adapter check, once `scripts/import_last30days_evidence.py` is present:

```bash
python3 -m pytest -q influencer_marketing_system/tests/test_last30days_import.py
```

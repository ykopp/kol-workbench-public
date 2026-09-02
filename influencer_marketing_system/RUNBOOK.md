# KOL Workbench Runbook

This runbook covers the current L1 -> L2 -> L3 workflow, free Instagram/TikTok public-web discovery, optional OpenCLI Instagram enrichment, and the artifacts to inspect before using results for outreach decisions.

Public discovery results first enter `processed/discovery_candidates.tsv`. Review them in `Find & review > Evidence review` and record one of four lifecycle states: `pending`, `needs_evidence`, `approved`, or `rejected`. Approval moves records into the historical library and canonical `processed/creator_profiles.tsv`; L2/L3 intentionally ignore every unapproved discovery row. Review reasons and reviewer metadata are retained in the candidate table and append-only `processed/discovery_review_events.jsonl`.

## Quick Start

Run all commands from the cloned repository root:

```bash
cd kol-workbench-public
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
`origin/main`. Before fetching, the updater requires `origin` to be the canonical
`https://github.com/ykopp/kol-workbench-public.git` HTTPS URL or its GitHub SSH
equivalent. Ignored local runtime data remains untouched. A ZIP download must be
replaced with a proper Git clone before one-click updates can work.

## Local Security Boundary

The macOS and Windows launchers require Python 3.11 or newer, repair a managed
`.venv` that is missing `pip`, and bind Streamlit to `127.0.0.1`. The repository
configuration applies the same loopback binding to manual Streamlit runs. This app
does not provide remote-user authentication; do not change the address to `0.0.0.0`
or expose port 8501 through a public proxy or port forward.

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

## Manual Search Journal

Every `Find KOLs` or `Offline demo` action creates a bounded record in:

```text
data/processed/search_runs.jsonl
```

The journal records criteria, stage, source mode, candidate/exclusion counts,
partial failures, artifact references, and comparison counts against the prior
matching search. Candidate identities are stored only as hashes, and machine-local
absolute paths and credential-shaped text are sanitized. Use the `Recent searches`
expander in the web interface for the operator view.

## Seed Lookalike Discovery

Open `Analysis & recommendations > Similar creators`.

- `KOL link` accepts a YouTube, Instagram, or TikTok creator profile URL. The
  system builds a best-effort public seed profile, derives bounded topic terms,
  runs the existing free discovery adapters, removes the seed itself and
  classified non-KOL accounts, and ranks the remaining candidates.
- `Quality pool` uses a reviewed historical creator as the seed. Current
  cooldown members can be excluded before candidates are ranked.
- `Compare current pool` is the legacy local-only comparison and never recalls
  a new account.

Similarity is not cooperation suitability. Each result keeps three separate
values: `similarity_score`, `replacement_score`, and `similarity_confidence`.
Unavailable dimensions stay null and lower confidence; they do not receive a
neutral or zero-performance score. `replacement_basis=similarity_proxy_only`
means no campaign-target evidence was available, so the value must not be read
as a predicted cooperation outcome.

Seed-to-candidate relation records are stored separately from creator profiles:

```text
data/processed/similarity_search_runs.jsonl
```

New candidates still enter `discovery_candidates.tsv` as review work and do not
reach L2/L3 until approved.

## Collaboration Reviews and Quality Pool

In the `Quality pool` mode, expand `Add completed collaboration review`.
Record the campaign objective, product, market, actual and target primary
result, actual and target cost per result, content quality, execution, brand
fit, evidence links, and any compliance risk.

The objective must be one of:

```text
awareness
review_authority
conversion
competitor_audience
```

The score uses only known components. One high-scoring collaboration can become
`promising`; at least two matching segment reviews plus sufficient confidence
are required for `proven`. Compliance or brand-safety risk produces `excluded`
regardless of the numeric result.

Artifacts:

```text
data/processed/collaboration_reviews.jsonl
data/processed/quality_pool.json
```

The quality-pool segment is:

```text
campaign objective | product | market | platform
```

This prevents an awareness creator from being averaged together with a
conversion or review-authority creator.

## Candidate Review Lifecycle

In `Evidence review`, select one or more rows and choose:

- `Approve`: move into historical library and `creator_profiles.tsv` for L2/L3.
- `Needs evidence`: keep in discovery with a required reason.
- `Reject`: keep an auditable decision and remove the identity from scoring inputs.

All structured evidence is also available in
`data/processed/evidence_records.jsonl`; legacy `evidence_links` fields remain
readable for compatibility.

## Monitor-to-Candidate Bridge

After a manual PR/social monitor run, open `PR & competitor monitor > PR & social
monitor`. The candidate section only considers evidence aligned to the current run
window. A record requires a public mention URL, a traceable social profile or
handle, and personal-creator evidence. Explicit or classified brands, IBD/retailers,
media, and organizations remain in monitoring with an exclusion reason. Selected
records enter `discovery_candidates.tsv` as `pending`; demographic and audience
fields remain unknown and no score is generated before approval.

## Instagram Free Discovery

The current free Instagram path is not full Instagram internal search. It combines:

- prior KOL_PR/skill artifacts
- public web search seeds
- optional external search result CSV/TSV imports
- optional Instaloader enrichment
- optional logged-in Playwright session enrichment

The team-facing `Find KOLs` page also supports an optional Agent Reach/OpenCLI
path. It uses the existing local Chrome Instagram session and falls back to
public web search. It does not copy cookies, credentials, or a browser profile
into this repository.

Run the bounded team search with OpenCLI enabled:

```bash
python3 -m influencer_marketing_system.scripts.team_quickstart \
  --platform instagram \
  --market "North America" \
  --topic "urban cycling, e-bike safety" \
  --instagram-opencli
```

The same option is exposed as `Use local Instagram login (OpenCLI)` under
`Find KOLs > Search depth`. If the executable is missing, the switch is disabled.
If account search, authentication, rate limits, or response parsing fail, the
run records a partial source failure and keeps available public-web results.

OpenCLI profile rows can supply display name, bio, follower count, and post
count. Recent-feed rows can support topic and account-type review, but the
current output does not expose a canonical post URL. They therefore never
become `ContentMetric` rows or clickable content evidence.

When public search and OpenCLI return too few profiles, `Find KOLs` can use the
optional EgoLite real-browser fallback. Enable `Use EgoLite browser fallback`
or add `--ego-browser-fallback` to `team_quickstart`. The fallback runs in an
isolated browser task, extracts strict Instagram/TikTok result URLs, and closes
its temporary tabs. It does not save cookies or browser profiles in this repo.

EgoLite statuses are written under `diagnostics.ego_browser`:

- `ok`: browser results were parsed
- `no_results`: browser completed with no matching platform rows
- `captcha`: manual browser verification is required
- `user_control_required`: the user currently owns the EgoLite task space
- `timeout`: the browser subprocess exceeded its hard budget
- `unavailable`: EgoLite is not installed

These states are source outcomes, not creator-performance evidence.

The browser fallback uses a relaxed query after the structured search
underperforms, but still requires topic text in the returned title or snippet.
For Instagram/TikTok content URLs, the visible SERP author is mapped to a
canonical profile while the original post remains the evidence link. Brand,
retailer, media, and organization signals continue through the account
classifier; unresolved identities stay in the review queue.

## Optional Scrapling Social Probes

The PR/social monitor does not run Scrapling by default. These probes are
diagnostic only and do not become scored mentions. Enable them manually with
`--social-scraping`; the subprocess is terminated after
`SCRAPLING_SOCIAL_BUDGET_SECONDS` (20 seconds by default). A timeout is reported
as a partial stage rather than an empty result.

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
- `error_code`: `captcha`, `rate_limited`, `timeout`, or provider error when applicable
- `error`: search or parser error, if any

For `Find KOLs`, inspect the run-specific
`data/reports/team_shortlists/*_diagnostics.json` file. The
`diagnostics.instagram_opencli` section distinguishes:

- `schema_drift_or_login_response`: the command returned HTML or an unexpected response
- `auth_required`: the local Instagram session needs login
- `rate_limited`: Instagram throttled the request
- `timeout`: the bounded OpenCLI command exceeded its budget
- `unavailable`: OpenCLI is not installed

These states mean the source is incomplete. They must not be interpreted as a
verified zero-result search.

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

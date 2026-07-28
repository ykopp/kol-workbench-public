"""KOL discovery source based on the user's KOL strategy workflow outputs.

This source turns prior skill artifacts in KOL_PR/ into reproducible seed
profiles. It does not pretend to do logged-in Instagram scraping; instead it
extracts public evidence, marks weak records as Needs Review, and keeps the
source file trace for manual follow-up.
"""

from __future__ import annotations

import csv
import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, List, Optional
from urllib.parse import urlparse

import sys

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from influencer_marketing_system.shared.models import ContentMetric, CreatorProfile
from influencer_marketing_system.shared.utils import classify_content_type, clean_text, extract_handle, normalize_url, parse_compact_number
from .account_classifier import classify_account
from .base import BaseDataSource


_KOL_PR_DIR = Path(__file__).resolve().parents[3] / "KOL_PR"

OFFICIAL_HANDLES = {
    "lumoshelmet",
    "ridelumos",
    "livallhelmets",
    "senaoutdoors",
    "senatechnologies",
    "unit1gear",
    "explorethousand",
    "thousand",
}

NON_CREATOR_HANDLES = {
    "alo",
    "apple",
    "asus",
    "bauerhockey",
    "bell",
    "bellhelmets",
    "bethesda",
    "cardosystems_india",
    "colourpop",
    "girocycling",
    "hockeycanada",
    "hulu",
    "kask_sport",
    "kyt",
    "livall",
    "madam_glam",
    "meta",
    "pocsports",
    "popular",
    "raybanmeta",
    "smithoptics",
    "suunto",
    "xbox",
}

INSTAGRAM_RESERVED = {
    "about",
    "accounts",
    "developer",
    "explore",
    "p",
    "reel",
    "reels",
    "tv",
}

NORTH_AMERICA_HINTS = {
    "north america",
    "usa",
    "u.s.",
    "united states",
    "canada",
    "new york",
    "california",
    "los angeles",
    "san francisco",
    "seattle",
    "portland",
    "boston",
    "chicago",
    "austin",
    "toronto",
    "vancouver",
    "montreal",
}

UNITED_KINGDOM_HINTS = {
    "united kingdom",
    "u.k.",
    "london",
    "manchester",
    "birmingham",
    "glasgow",
}

EUROPE_HINTS = {
    "europe",
    "european",
    "germany",
    "france",
    "italy",
    "spain",
    "netherlands",
    "amsterdam",
    "berlin",
    "paris",
}

CATEGORY_KEYWORDS = (
    "bike",
    "bicycle",
    "cycling",
    "cyclist",
    "commute",
    "commuter",
    "urban",
    "ebike",
    "e-bike",
    "helmet",
    "safety",
    "smart helmet",
    "micromobility",
)

SCENE_KEYWORDS = (
    "car free",
    "car-free",
    "edc",
    "everyday carry",
    "sustainable transport",
    "family biking",
    "outdoor",
    "city ride",
    "bikelife",
)

COMPETITOR_KEYWORDS = (
    "lumos",
    "livall",
    "sena",
    "unit 1",
    "unit1",
    "thousand",
    "cardo",
)


@dataclass
class DiscoveryEvidence:
    platform: str
    creator_name: str = ""
    handle: str = ""
    profile_url: str = ""
    evidence_url: str = ""
    evidence_text: str = ""
    title: str = ""
    market: str = ""
    source_file: str = ""
    relationship_type: str = ""
    confidence: float = 0.55
    observed_or_inferred: str = "Inferred"
    categories: set[str] = field(default_factory=set)
    brands: set[str] = field(default_factory=set)
    account_type: str = "unknown"
    account_type_confidence: float = 0.0
    account_type_reason: str = ""
    kol_eligibility: str = "needs_review"


class SkillKOLDiscoverySource(BaseDataSource):
    """Import discovery candidates from KOL workflow artifacts."""

    platform_key = "skill_kol_discovery"

    def __init__(self, kol_pr_dir: Optional[Path] = None):
        self.kol_pr_dir = Path(kol_pr_dir) if kol_pr_dir else _KOL_PR_DIR
        self.official_handles = OFFICIAL_HANDLES | self._load_official_handles()
        self.excluded_handles = self.official_handles | NON_CREATOR_HANDLES
        self.last_excluded_profiles: list[CreatorProfile] = []

    def search(
        self,
        query: str = "",
        max_results: int = 100,
        platform: str = "instagram",
        market: str = "North America",
    ) -> List[dict[str, Any]]:
        profiles = self.discover_profiles(platform=platform, market=market, max_results=max_results)
        return [p.to_dict() for p in profiles]

    def fetch_profile(self, profile_url: str) -> CreatorProfile:
        return CreatorProfile()

    def fetch_content(self, profile_url: str, max_items: int = 10) -> List[ContentMetric]:
        return []

    def fetch_metrics(self, profile_url: str, content_urls: List[str]) -> List[ContentMetric]:
        return []

    def discover_profiles(
        self,
        platform: str = "instagram",
        market: str = "North America",
        max_results: int = 100,
    ) -> List[CreatorProfile]:
        """Return creator profiles from prior KOL workflow artifacts."""
        platform = platform.lower()
        candidates: dict[str, list[DiscoveryEvidence]] = defaultdict(list)
        self.last_excluded_profiles = []

        for evidence in self._iter_evidence_rows(platform=platform):
            key = self._dedupe_key(evidence)
            if not key:
                continue
            candidates[key].append(evidence)

        profiles: list[CreatorProfile] = []
        for key, rows in candidates.items():
            profile = self._merge_evidence(key, rows, target_market=market)
            if not profile:
                continue
            if profile.kol_eligibility == "excluded":
                self.last_excluded_profiles.append(profile)
            else:
                profiles.append(profile)

        profiles.sort(key=lambda p: (p.confidence, bool(p.profile_url), p.name), reverse=True)
        return profiles[:max_results]

    def _iter_evidence_rows(self, platform: str) -> Iterable[DiscoveryEvidence]:
        yield from self._from_structured_tables(platform)
        yield from self._from_markdown_reports(platform)
        yield from self._from_search_hits(platform)

    def _from_structured_tables(self, platform: str) -> Iterable[DiscoveryEvidence]:
        table_names = (
            "kol_action_log_enriched_2026-03-04.csv",
            "kol_action_log.csv",
            "kol_content_action_log.csv",
            "lumos_kol_koc_integrated_metrics_2026-05-12.tsv",
            "lumos_kol_koc_shortlist_2026-05-12.tsv",
            "lumos_kol_koc_master_v2_2026-05-12.tsv",
        )
        for filename in table_names:
            path = self.kol_pr_dir / filename
            if not path.exists():
                continue
            delimiter = "\t" if path.suffix == ".tsv" else ","
            with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
                for row in csv.DictReader(f, delimiter=delimiter):
                    row_platform = self._row_platform(row)
                    if platform not in row_platform:
                        continue
                    text = " ".join(str(v or "") for v in row.values())
                    yield self._evidence_from_text(
                        text=text,
                        platform=platform,
                        source_file=filename,
                        title=(
                            row.get("title_or_caption")
                            or row.get("title")
                            or row.get("最近5条内容标题")
                            or row.get("Creator")
                            or row.get("创作者名称")
                            or row.get("账号/创作者名称")
                            or ""
                        ),
                        evidence_url=(
                            row.get("action_url")
                            or row.get("url")
                            or row.get("Profile URL")
                            or row.get("creator_profile_url")
                            or ""
                        ),
                        creator_name=(
                            row.get("creator_name")
                            or row.get("Creator")
                            or row.get("创作者名称")
                            or row.get("账号/创作者名称")
                            or ""
                        ),
                        handle=row.get("creator_handle", ""),
                        market=row.get("region") or row.get("市场") or "",
                        relationship_type=row.get("relationship_type") or row.get("风险标记") or "",
                        confidence=self._safe_float(row.get("confidence"), default=0.62),
                        observed_or_inferred=row.get("observed_or_inferred") or "Inferred",
                    )

    def _from_search_hits(self, platform: str) -> Iterable[DiscoveryEvidence]:
        path = self.kol_pr_dir / "search_hits.csv"
        if not path.exists():
            return
        with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
            for row in csv.DictReader(f):
                row_platform = (row.get("platform") or "").strip().lower()
                if row_platform != platform:
                    continue
                text = f"{row.get('title', '')} {row.get('snippet', '')} {row.get('query', '')}"
                yield self._evidence_from_text(
                    text=text,
                    platform=platform,
                    source_file=path.name,
                    title=row.get("title", ""),
                    evidence_url=row.get("url", ""),
                    relationship_type=row.get("query_type", ""),
                    confidence=0.52,
                    observed_or_inferred="Inferred",
                )

    def _from_markdown_reports(self, platform: str) -> Iterable[DiscoveryEvidence]:
        for path in self.kol_pr_dir.glob("*.md"):
            text = path.read_text(encoding="utf-8", errors="ignore")
            if platform not in text.lower() and f"{platform}.com" not in text.lower():
                continue
            for line in text.splitlines():
                if platform not in line.lower() and f"{platform}.com" not in line.lower():
                    continue
                yield self._evidence_from_text(
                    text=line,
                    platform=platform,
                    source_file=path.name,
                    title=line,
                    evidence_url=self._first_url(line),
                    confidence=0.50,
                    observed_or_inferred="Inferred",
                )

    def _evidence_from_text(
        self,
        text: str,
        platform: str,
        source_file: str,
        title: str = "",
        evidence_url: str = "",
        creator_name: str = "",
        handle: str = "",
        market: str = "",
        relationship_type: str = "",
        confidence: float = 0.55,
        observed_or_inferred: str = "Inferred",
    ) -> DiscoveryEvidence:
        text = text or ""
        profile_url = self._first_profile_url(text, platform)
        inferred_handle = self._clean_handle(handle) or self._clean_handle(extract_handle(profile_url, platform))
        if not inferred_handle:
            inferred_handle = self._first_at_handle(text)
        if inferred_handle and platform == "instagram":
            profile_url = f"https://www.instagram.com/{inferred_handle}/"
        elif inferred_handle and platform == "tiktok":
            profile_url = f"https://www.tiktok.com/@{inferred_handle}"
        if inferred_handle and inferred_handle.lower() in self.excluded_handles:
            creator_name = creator_name or inferred_handle

        categories = self._categories_from_text(text)
        brands = {kw for kw in COMPETITOR_KEYWORDS if kw in text.lower()}
        inferred_market = market or self._infer_market(text)

        if not creator_name and inferred_handle:
            creator_name = f"@{inferred_handle}"
        if not creator_name:
            creator_name = self._name_from_title(title)

        identity_key = inferred_handle.lower().lstrip("@")
        classification = classify_account(
            name=creator_name,
            handle=inferred_handle,
            evidence_text=text,
            known_brand_or_official=identity_key in self.excluded_handles,
        )

        return DiscoveryEvidence(
            platform=platform,
            creator_name=clean_text(creator_name, 120),
            handle=inferred_handle,
            profile_url=normalize_url(profile_url),
            evidence_url=normalize_url(evidence_url),
            evidence_text=clean_text(text, 500),
            title=clean_text(title or text, 300),
            market=inferred_market,
            source_file=source_file,
            relationship_type=relationship_type,
            confidence=confidence,
            observed_or_inferred=observed_or_inferred,
            categories=categories,
            brands=brands,
            account_type=classification.account_type,
            account_type_confidence=classification.confidence,
            account_type_reason=classification.reason,
            kol_eligibility=classification.kol_eligibility,
        )

    def _merge_evidence(
        self,
        key: str,
        rows: list[DiscoveryEvidence],
        target_market: str,
    ) -> Optional[CreatorProfile]:
        if not rows:
            return None
        best = max(rows, key=lambda r: (bool(r.profile_url), r.confidence, len(r.title)))
        if not best.creator_name:
            return None
        if not best.handle and not best.profile_url:
            return None

        categories = sorted({c for r in rows for c in r.categories})
        brands = sorted({b for r in rows for b in r.brands})
        strongest_classification = max(
            rows,
            key=lambda row: (
                row.account_type_confidence,
                row.account_type != "unknown",
                row.kol_eligibility == "excluded",
            ),
        )
        account_type = strongest_classification.account_type
        classified_rows = [row for row in rows if row.account_type == account_type]
        account_type_confidence = max(row.account_type_confidence for row in classified_rows)
        account_type_reason = next(
            (row.account_type_reason for row in classified_rows if row.account_type_reason),
            "",
        )
        kol_eligibility = {
            "creator": "eligible",
            "unknown": "needs_review",
        }.get(account_type, "excluded")
        market = best.market or target_market
        if target_market and target_market.lower() != "global" and best.market in {"", "Global"}:
            market = f"{target_market} / Needs Review"
        confidence = min(0.95, max(r.confidence for r in rows) + min(len(rows), 5) * 0.03)
        if not best.profile_url:
            confidence = min(confidence, 0.58)

        profile_url = best.profile_url or best.evidence_url
        if best.handle and not best.profile_url and best.platform == "instagram":
            profile_url = f"https://www.instagram.com/{best.handle}/"
        elif best.handle and best.platform == "tiktok":
            profile_url = f"https://www.tiktok.com/@{best.handle}"

        relationship = "competitor_collab" if brands else "category_related"
        note_parts = [f"{len(rows)} evidence rows from KOL skill artifacts"]
        if best.title:
            note_parts.append(f"sample: {best.title}")
        if best.evidence_text:
            note_parts.append(f"public evidence: {best.evidence_text}")
        if not best.profile_url:
            note_parts.append("profile URL inferred or missing; verify manually")

        creator_id_seed = f"{best.platform}:{best.handle or key}"
        return CreatorProfile(
            creator_id=f"{best.platform}_{self._slug(creator_id_seed)}",
            name=best.creator_name,
            handle=best.handle,
            platform=best.platform,
            profile_url=profile_url,
            followers=None,
            market=market,
            content_categories=categories or ["Commuter lifestyle"],
            bio=" | ".join(note_parts),
            is_brand_collab=False,
            brand_relationship=relationship,
            collab_brand_list=brands,
            account_type=account_type,
            account_type_confidence=account_type_confidence,
            account_type_reason=account_type_reason,
            kol_eligibility=kol_eligibility,
            collected_at=datetime.now().isoformat(),
            source=f"skill_kol_discovery:{best.source_file}",
            confidence=round(confidence, 2),
            observed_or_inferred="Observed" if best.profile_url else "Inferred",
        )

    def _row_platform(self, row: dict[str, str]) -> str:
        value = (
            row.get("platform")
            or row.get("平台")
            or row.get("Platform")
            or ""
        )
        return str(value).strip().lower()

    def _dedupe_key(self, evidence: DiscoveryEvidence) -> str:
        if evidence.handle:
            return f"{evidence.platform}:{evidence.handle.lower()}"
        if evidence.profile_url:
            return f"{evidence.platform}:{evidence.profile_url.lower()}"
        if evidence.creator_name and evidence.creator_name.lower() not in {"unknown", "needs review"}:
            return f"{evidence.platform}:{evidence.creator_name.lower()}"
        if evidence.evidence_url:
            return f"{evidence.platform}:evidence:{evidence.evidence_url.lower()}"
        return ""

    def _load_official_handles(self) -> set[str]:
        path = self.kol_pr_dir / "account_map.csv"
        if not path.exists():
            return set()
        handles: set[str] = set()
        with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
            for row in csv.DictReader(f):
                if str(row.get("is_official", "")).strip().lower() != "yes":
                    continue
                handle = (row.get("account_handle") or "").strip().lstrip("@").lower()
                if handle:
                    handles.add(handle)
                url_handle = extract_handle(row.get("account_url", ""), row.get("platform", "").lower())
                if url_handle:
                    handles.add(url_handle.lower())
        return handles

    def _first_profile_url(self, text: str, platform: str) -> str:
        pattern = rf"https?://(?:www\.)?{re.escape(platform)}\.com/[A-Za-z0-9._/-]+"
        for match in re.finditer(pattern, text, flags=re.I):
            url = match.group(0).rstrip(").,|]")
            handle = extract_handle(url, platform)
            if handle and handle.lower() not in INSTAGRAM_RESERVED:
                return url
        return ""

    def _first_url(self, text: str) -> str:
        match = re.search(r"https?://[^\s)|\]]+", text or "")
        return match.group(0).rstrip(".,") if match else ""

    def _first_at_handle(self, text: str) -> str:
        for match in re.finditer(r"(?<![\w.])@([A-Za-z][A-Za-z0-9._]{2,29})", text or ""):
            handle = self._clean_handle(match.group(1))
            if handle.lower() not in self.excluded_handles:
                return handle
        return ""

    def _clean_handle(self, handle: str) -> str:
        return (handle or "").strip().lstrip("@").rstrip("._").strip()

    def _categories_from_text(self, text: str) -> set[str]:
        low = text.lower()
        categories = {classify_content_type(text)}
        if any(kw in low for kw in CATEGORY_KEYWORDS):
            categories.add("Cycling safety")
        if any(kw in low for kw in SCENE_KEYWORDS):
            categories.add("Cross-domain lifestyle")
        if any(kw in low for kw in COMPETITOR_KEYWORDS):
            categories.add("Competitor evidence")
        return {c for c in categories if c and c != "Other"}

    def _infer_market(self, text: str) -> str:
        low = text.lower()
        if any(hint in low for hint in NORTH_AMERICA_HINTS):
            return "North America"
        if any(hint in low for hint in UNITED_KINGDOM_HINTS):
            return "United Kingdom"
        if any(hint in low for hint in EUROPE_HINTS):
            return "Europe"
        return "Global"

    def _name_from_title(self, title: str) -> str:
        title = clean_text(re.sub(r"\s+-\s+instagram\.com.*$", "", title or "", flags=re.I), 100)
        title = re.sub(r"^[|#*\-\s]+", "", title)
        if not title:
            return "Instagram candidate - Needs Review"
        return title[:80]

    def _safe_float(self, value: Any, default: float) -> float:
        try:
            if value in ("", None):
                return default
            return float(value)
        except (TypeError, ValueError):
            return default

    def _slug(self, value: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
        if slug:
            return slug[:80]
        return hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]

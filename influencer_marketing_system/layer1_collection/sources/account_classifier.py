"""Evidence-based account type classification for KOL discovery."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class AccountClassification:
    account_type: str
    confidence: float
    reason: str
    kol_eligibility: str


_IBD_PHRASES = (
    "bike shop",
    "bicycle shop",
    "cycle shop",
    "bike store",
    "bicycle store",
    "cycling store",
    "bike dealer",
    "bicycle dealer",
    "cycle dealer",
    "bike retailer",
    "bicycle retailer",
    "local bike shop",
    "bike repair shop",
    "bike sales and service",
    "bicycle sales and service",
    "authorized bicycle dealer",
    "authorized bike dealer",
)

_COMMERCE_PHRASES = (
    "authorized dealer",
    "shop online",
    "store hours",
    "visit our store",
    "service department",
    "sales and service",
    "bike fitting",
    "bicycle fitting",
    "bike rentals",
    "bicycle rentals",
    "showroom",
    "in stock",
    "we carry",
    "shop our",
    "buy online",
    "call or text",
    "gear advisor",
    "largest selection",
)

_BRAND_PHRASES = (
    "official brand",
    "official account",
    "official channel",
    "manufacturer",
    "product company",
    "brand channel",
    "creator program",
    "ambassador program",
)

_MEDIA_PHRASES = (
    "cycling magazine",
    "bike magazine",
    "bicycle magazine",
    "cycling news",
    "bike news",
    "editorial team",
    "media publication",
    "digital publication",
)

_ORGANIZATION_PHRASES = (
    "cycling association",
    "bicycle association",
    "cycling federation",
    "bike advocacy",
    "bicycle advocacy",
    "nonprofit organization",
    "non-profit organization",
    "cycling club",
    "government department",
)

_CREATOR_PHRASES = (
    "content creator",
    "cycling creator",
    "bike creator",
    "motorbike creator",
    "motorbikes creator",
    "independent creator",
    "independent reviewer",
    "product reviewer",
    "cycling reviewer",
    "bike reviewer",
    "cycling youtuber",
    "bike youtuber",
    "cycling blogger",
    "bike blogger",
    "personal channel",
    "professional cyclist",
    "cycling coach",
    "bike coach",
    "athlete creator",
    "ride with me",
    "day in the life",
    "my review",
    "i tested",
)

_KNOWN_MEDIA_NAMES = (
    "bikeradar",
    "cycling weekly",
    "cyclingnews",
    "bicycling magazine",
    "global cycling network",
    "gcn tech",
    "road.cc",
    "pinkbike",
)

_IBD_NAME_PATTERN = re.compile(
    r"(?:^|\b)(?:bike|bicycle|cycle|cycling)\s*"
    r"(?:shop|store|warehouse|outfitters|center|centre|cyclery)(?:\b|$)"
    r"|(?:\b)(?:bicycles|cyclery)\s*$",
    flags=re.I,
)

_BUSINESS_NAME_PATTERN = re.compile(
    r"(?:^|\b)(?:shop|store|outlet|showroom|official)\s*$",
    flags=re.I,
)

_ORGANIZATION_NAME_PATTERN = re.compile(
    r"(?:^|\b)(?:foundation|association|federation|nonprofit|non-profit)\s*$",
    flags=re.I,
)

_PRODUCT_ACCOUNT_NAME_PATTERN = re.compile(
    r"(?:^|\b)(?:helmet|helmets|cycling gear)\s*$",
    flags=re.I,
)

_NON_PERSON_NAME_WORDS = {
    "adventures",
    "association",
    "bike",
    "bikes",
    "biking",
    "club",
    "company",
    "cycles",
    "cycling",
    "experts",
    "family",
    "federation",
    "foundation",
    "gear",
    "helmets",
    "media",
    "official",
    "shop",
    "store",
    "team",
    "the",
    "wheels",
}


def _matches(text: str, phrases: Iterable[str]) -> list[str]:
    return [phrase for phrase in phrases if phrase in text]


def _looks_like_person_name(name: str) -> bool:
    words = re.findall(r"[A-Za-z][A-Za-z'\-]+", name.strip())
    if not 2 <= len(words) <= 4:
        return False
    if any(word.casefold() in _NON_PERSON_NAME_WORDS for word in words):
        return False
    return all(word[0].isupper() for word in words)


def classify_account(
    *,
    name: str = "",
    handle: str = "",
    evidence_text: str = "",
    known_brand_or_official: bool = False,
    allow_person_name: bool = False,
) -> AccountClassification:
    """Classify an account conservatively from public name and evidence text."""
    identity = f"{name} {handle}".strip().lower()
    text = re.sub(r"\s+", " ", f"{identity} {evidence_text}".lower()).strip()

    if known_brand_or_official:
        return AccountClassification("brand", 0.98, "known brand or official account", "excluded")

    signals: dict[str, list[str]] = {
        "ibd_retailer": _matches(text, _IBD_PHRASES),
        "brand": _matches(text, _BRAND_PHRASES),
        "media_publisher": _matches(text, _MEDIA_PHRASES),
        "organization": _matches(text, _ORGANIZATION_PHRASES),
        "creator": _matches(text, _CREATOR_PHRASES),
    }
    scores = {key: len(values) * 3 for key, values in signals.items()}
    for strong_type in ("brand", "media_publisher", "organization"):
        scores[strong_type] = len(signals[strong_type]) * 4

    if _IBD_NAME_PATTERN.search(identity):
        scores["ibd_retailer"] += 3
        signals["ibd_retailer"].append("business-style account name")
    if re.search(r"(?:shop|store)(?:$|[._-])", handle.lower().lstrip("@")):
        scores["ibd_retailer"] += 5
        signals["ibd_retailer"].append("shop/store handle marker")
    commerce = _matches(text, _COMMERCE_PHRASES)
    if commerce:
        scores["ibd_retailer"] += min(4, len(commerce) * 2)
        signals["ibd_retailer"].extend(commerce)
    known_media = [value for value in _KNOWN_MEDIA_NAMES if value in identity]
    if known_media:
        scores["media_publisher"] += 6
        signals["media_publisher"].extend(known_media)
    if re.search(r"official(?:$|[._-])", handle.lower().lstrip("@")):
        scores["brand"] += 5
        signals["brand"].append("official handle marker")
    if _BUSINESS_NAME_PATTERN.search(name.strip()):
        scores["brand"] += 5
        signals["brand"].append("business-style shop/store name")
    if _ORGANIZATION_NAME_PATTERN.search(name.strip()):
        scores["organization"] += 5
        signals["organization"].append("organization-style account name")
    if _PRODUCT_ACCOUNT_NAME_PATTERN.search(name.strip()):
        scores["brand"] += 5
        signals["brand"].append("product-style account name")
    if allow_person_name and _looks_like_person_name(name):
        scores["creator"] += 3
        signals["creator"].append("person-style public display name")

    if re.search(r"\b(reviews?|reviewed|tests?|tested|unboxing|how to|tutorial)\b", text):
        scores["creator"] += 3
        signals["creator"].append("creator-style content")
    if not signals["creator"] and re.search(
        r"\b(?:independent|content|cycling|bike|travel|fitness)\s+creator\b|"
        r"\bcreator\s+(?:based|sharing|reviewing|who)\b",
        text,
    ):
        scores["creator"] += 3
        signals["creator"].append("explicit creator identity")
    if re.search(
        r"\b(?:hi[, ]+)?i(?:['\u2019]m| am| make| review| test| put| share)\b|"
        r"\bjoin me\b|\bmy (?:channel|passion)\b",
        text,
    ):
        scores["creator"] += 4
        signals["creator"].append("first-person channel description")
    if re.search(r"\bwith\s+[a-z]{2,20}\b", name.lower()):
        scores["creator"] += 3
        signals["creator"].append("person-led channel name")

    non_creator_types = ("ibd_retailer", "brand", "media_publisher", "organization")
    strongest_non_creator = max(non_creator_types, key=lambda key: scores[key])
    non_creator_score = scores[strongest_non_creator]
    creator_score = scores["creator"]

    if non_creator_score >= 4 and non_creator_score >= creator_score + 2:
        reason = ", ".join(dict.fromkeys(signals[strongest_non_creator]))[:240]
        confidence = min(0.96, 0.62 + non_creator_score * 0.04)
        return AccountClassification(strongest_non_creator, round(confidence, 2), reason, "excluded")
    if creator_score >= 3 and creator_score >= non_creator_score:
        reason = ", ".join(dict.fromkeys(signals["creator"]))[:240]
        confidence = min(0.94, 0.64 + creator_score * 0.035)
        return AccountClassification("creator", round(confidence, 2), reason, "eligible")

    return AccountClassification(
        "unknown",
        0.35,
        "insufficient public evidence to confirm an individual creator",
        "needs_review",
    )

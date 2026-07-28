"""Evidence-aware targeting criteria for creator discovery."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Iterable

from .models import CreatorProfile


AGE_BANDS = ("18-24", "25-34", "35-44", "45-54", "55+")
CREATOR_TYPES = ("reviewer", "commuter", "athlete", "coach", "lifestyle", "tech")
AUDIENCE_FOCUS_OPTIONS = ("women", "men", "all_genders")
CONTENT_LANGUAGES = ("english", "spanish", "french")
TARGETING_MODES = ("rank_all", "evidence_only")

_TYPE_TERMS = {
    "reviewer": ("review", "reviewer", "tested", "comparison", "unboxing", "gear roundup"),
    "commuter": ("commute", "commuter", "urban cycling", "city ride", "everyday cycling"),
    "athlete": ("athlete", "racer", "racing", "professional cyclist", "competition"),
    "coach": ("coach", "tutorial", "how to", "safety tips", "educator", "training"),
    "lifestyle": ("lifestyle", "vlog", "day in the life", "family biking", "daily ride"),
    "tech": ("tech", "technology", "gadget", "smart helmet", "e-bike", "ebike"),
}

_AUDIENCE_AGE_TERMS = {
    "18-24": ("gen z", "young adult", "college cycling", "student cyclist"),
    "25-34": ("millennial", "young professional", "young professionals"),
    "35-44": ("family biking", "cycling parents", "working parents"),
    "45-54": ("midlife cyclist", "masters cycling", "over 40"),
    "55+": ("senior cyclist", "older riders", "over 50", "over 60", "mature cyclist"),
}

_AUDIENCE_FOCUS_TERMS = {
    "women": ("women cyclists", "women's cycling", "female riders", "for women"),
    "men": ("men cyclists", "men's cycling", "male riders", "for men"),
    "all_genders": ("all genders", "men and women", "unisex", "everyone"),
}

_LANGUAGE_TERMS = {
    "spanish": ("espanol", "espanola", "ciclismo", "bicicleta", "ciclista"),
    "french": ("francais", "cyclisme", "velo", "cycliste"),
}

_LANGUAGE_TOKEN_SIGNALS = {
    "english": {
        "and", "bike", "channel", "creator", "cycling", "for", "from", "helmet",
        "review", "reviews", "safety", "test", "tests", "the", "this", "with",
    },
    "spanish": {
        "analisis", "bicicleta", "bicicletas", "canal", "casco", "ciclistas", "ciclismo",
        "con", "de", "del", "el", "la", "los", "para", "prueba", "seguridad", "sobre",
        "una", "y",
    },
    "french": {
        "avec", "casque", "chaine", "cyclisme", "cycliste", "de", "des", "du", "essai",
        "et", "la", "le", "les", "pour", "securite", "sur", "un", "une", "velo",
    },
}


def _normalize_values(values: Iterable[str], allowed: tuple[str, ...]) -> tuple[str, ...]:
    allowed_set = set(allowed)
    normalized = []
    for value in values:
        item = str(value or "").strip().lower().replace(" ", "_")
        if item in allowed_set and item not in normalized:
            normalized.append(item)
    return tuple(normalized)


@dataclass(frozen=True)
class TargetingCriteria:
    creator_types: tuple[str, ...] = ()
    creator_age_band: str = ""
    audience_age_band: str = ""
    audience_focus: str = ""
    audience_interests: tuple[str, ...] = ()
    content_language: str = ""
    follower_min: int | None = None
    follower_max: int | None = None
    mode: str = "rank_all"

    @classmethod
    def from_dict(cls, value: dict[str, Any] | None) -> "TargetingCriteria":
        value = value or {}
        creator_types = value.get("creator_types") or ()
        interests = value.get("audience_interests") or ()
        if isinstance(creator_types, str):
            creator_types = re.split(r"[,;|]+", creator_types)
        if isinstance(interests, str):
            interests = re.split(r"[,;|]+", interests)

        creator_age = str(value.get("creator_age_band") or "").strip()
        audience_age = str(value.get("audience_age_band") or "").strip()
        audience_focus = str(value.get("audience_focus") or "").strip().lower().replace(" ", "_")
        language = str(value.get("content_language") or "").strip().lower()
        mode = str(value.get("mode") or "rank_all").strip().lower()

        def optional_int(key: str) -> int | None:
            raw = value.get(key)
            if raw in (None, ""):
                return None
            try:
                return max(0, int(raw))
            except (TypeError, ValueError):
                return None

        follower_min = optional_int("follower_min")
        follower_max = optional_int("follower_max")
        if follower_min is not None and follower_max is not None and follower_min > follower_max:
            follower_min, follower_max = follower_max, follower_min

        return cls(
            creator_types=_normalize_values(creator_types, CREATOR_TYPES),
            creator_age_band=creator_age if creator_age in AGE_BANDS else "",
            audience_age_band=audience_age if audience_age in AGE_BANDS else "",
            audience_focus=audience_focus if audience_focus in AUDIENCE_FOCUS_OPTIONS else "",
            audience_interests=tuple(
                dict.fromkeys(
                    re.sub(r"\s+", " ", str(item or "").strip().lower())[:60]
                    for item in interests
                    if str(item or "").strip()
                )
            )[:8],
            content_language=language if language in CONTENT_LANGUAGES else "",
            follower_min=follower_min,
            follower_max=follower_max,
            mode=mode if mode in TARGETING_MODES else "rank_all",
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["creator_types"] = list(self.creator_types)
        data["audience_interests"] = list(self.audience_interests)
        return data

    def is_active(self) -> bool:
        return any(
            (
                self.creator_types,
                self.creator_age_band,
                self.audience_age_band,
                self.audience_focus,
                self.audience_interests,
                self.content_language,
                self.follower_min is not None,
                self.follower_max is not None,
            )
        )

    def summary(self) -> str:
        parts = []
        if self.creator_types:
            parts.append("creator_type=" + "/".join(self.creator_types))
        if self.creator_age_band:
            parts.append(f"creator_age={self.creator_age_band}")
        if self.audience_age_band:
            parts.append(f"audience_age={self.audience_age_band}")
        if self.audience_focus:
            parts.append(f"audience_focus={self.audience_focus}")
        if self.audience_interests:
            parts.append("interests=" + "/".join(self.audience_interests))
        if self.content_language:
            parts.append(f"language={self.content_language}")
        if self.follower_min is not None or self.follower_max is not None:
            parts.append(f"followers={self.follower_min or 0}-{self.follower_max or 'any'}")
        return "; ".join(parts)


def targeting_query_hints(criteria: TargetingCriteria) -> list[str]:
    """Return bounded search hints without changing core topic relevance checks."""
    hints = []
    type_hints = {
        "reviewer": "product reviewer",
        "commuter": "bike commuter creator",
        "athlete": "cycling athlete",
        "coach": "cycling coach",
        "lifestyle": "cycling lifestyle creator",
        "tech": "cycling tech creator",
    }
    hints.extend(type_hints[item] for item in criteria.creator_types if item in type_hints)
    hints.extend(criteria.audience_interests)
    if criteria.audience_age_band:
        terms = _AUDIENCE_AGE_TERMS.get(criteria.audience_age_band, ())
        if terms:
            hints.append(terms[0])
    if criteria.audience_focus:
        terms = _AUDIENCE_FOCUS_TERMS.get(criteria.audience_focus, ())
        if terms:
            hints.append(terms[0])
    language_hints = {
        "english": "English language creator",
        "spanish": "Spanish language creator",
        "french": "French language creator",
    }
    if criteria.content_language in language_hints:
        hints.append(language_hints[criteria.content_language])
    return list(dict.fromkeys(hints))[:6]


def _profile_text(profile: CreatorProfile) -> str:
    return " ".join(
        (
            profile.name,
            profile.handle,
            profile.bio,
            profile.account_type_reason,
            " ".join(profile.content_categories),
        )
    ).lower()


def _external_language_text(profile: CreatorProfile) -> str:
    """Return creator-supplied/public evidence without generated discovery notes."""
    bio = profile.bio or ""
    generated = "evidence rows from kol skill artifacts" in bio.lower()
    if generated:
        evidence_parts = []
        for part in bio.split("|"):
            label, separator, value = part.strip().partition(":")
            if separator and label.strip().lower() in {"sample", "public evidence"}:
                evidence_parts.append(value.strip())
        bio = " ".join(evidence_parts)
    text = " ".join((profile.name, bio))
    return re.sub(r"https?://\S+", " ", text).lower()


def _english_language_match(text: str) -> bool:
    words = re.findall(r"\b[a-z]{2,}\b", text)
    if len(words) < 5:
        return False
    tokens = set(words)
    scores = {
        language: len(tokens.intersection(signals))
        for language, signals in _LANGUAGE_TOKEN_SIGNALS.items()
    }
    return scores["english"] >= 2 and scores["english"] > max(
        scores["spanish"], scores["french"]
    )


def _explicit_age(text: str) -> int | None:
    patterns = (
        r"\b(?:age[d]?\s*)?(\d{2})\s*(?:years? old|year-old|yo|y/o)\b",
        r"\b(?:i am|i'm)\s+(\d{2})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            age = int(match.group(1))
            if 18 <= age <= 100:
                return age
    return None


def _age_in_band(age: int, band: str) -> bool:
    if band == "55+":
        return age >= 55
    lower, upper = (int(value) for value in band.split("-", 1))
    return lower <= age <= upper


def _term_match(text: str, terms: Iterable[str]) -> str:
    return next((term for term in terms if term in text), "")


def evaluate_targeting(profile: CreatorProfile, criteria: TargetingCriteria) -> dict[str, Any]:
    """Evaluate only public text and metrics; unknown evidence is never treated as a mismatch."""
    if not criteria.is_active():
        return {
            "target_match_status": "not_requested",
            "target_match_score": "",
            "target_evidence_coverage": "",
            "target_match_reasons": "",
            "target_unknown_fields": "",
            "targeting_summary": "",
        }

    text = _profile_text(profile)
    language_text = _external_language_text(profile)
    matches: list[str] = []
    mismatches: list[str] = []
    unknown: list[str] = []
    total = 0

    if criteria.creator_types:
        total += 1
        matched_type = next(
            (
                creator_type
                for creator_type in criteria.creator_types
                if _term_match(text, _TYPE_TERMS.get(creator_type, ()))
            ),
            "",
        )
        if matched_type:
            matches.append(f"creator type signal: {matched_type}")
        else:
            unknown.append("creator_type")

    if criteria.creator_age_band:
        total += 1
        age = _explicit_age(text)
        if age is None:
            unknown.append("creator_age")
        elif _age_in_band(age, criteria.creator_age_band):
            matches.append(f"explicit public age fits {criteria.creator_age_band}")
        else:
            mismatches.append(f"explicit public age is outside {criteria.creator_age_band}")

    if criteria.audience_age_band:
        total += 1
        signal = _term_match(text, _AUDIENCE_AGE_TERMS.get(criteria.audience_age_band, ()))
        if signal:
            matches.append(f"audience-age content signal: {signal}")
        else:
            unknown.append("audience_age")

    if criteria.audience_focus:
        total += 1
        signal = _term_match(text, _AUDIENCE_FOCUS_TERMS.get(criteria.audience_focus, ()))
        if signal:
            matches.append(f"audience-focus content signal: {signal}")
        else:
            unknown.append("audience_focus")

    for interest in criteria.audience_interests:
        total += 1
        tokens = [token for token in re.findall(r"[a-z0-9]+", interest) if len(token) >= 3]
        if interest in text or (tokens and all(token in text for token in tokens)):
            matches.append(f"audience-interest proxy: {interest}")
        else:
            unknown.append(f"interest:{interest}")

    if criteria.content_language:
        total += 1
        language_match = False
        if criteria.content_language == "english":
            language_match = _english_language_match(language_text)
        else:
            language_match = bool(
                _term_match(language_text, _LANGUAGE_TERMS.get(criteria.content_language, ()))
            )
        if language_match:
            matches.append(f"public text language proxy: {criteria.content_language}")
        else:
            unknown.append("content_language")

    if criteria.follower_min is not None or criteria.follower_max is not None:
        total += 1
        if profile.followers is None:
            unknown.append("followers")
        else:
            lower = criteria.follower_min or 0
            upper = criteria.follower_max
            if profile.followers >= lower and (upper is None or profile.followers <= upper):
                matches.append("followers within target range")
            else:
                mismatches.append("followers outside target range")

    known = len(matches) + len(mismatches)
    if mismatches:
        status = "mismatch"
    elif known == total and total:
        status = "matched"
    elif matches:
        status = "partial_match"
    else:
        status = "evidence_insufficient"

    return {
        "target_match_status": status,
        "target_match_score": round(len(matches) / known * 100, 1) if known else "",
        "target_evidence_coverage": round(known / total * 100, 1) if total else "",
        "target_match_reasons": " | ".join(matches + mismatches),
        "target_unknown_fields": " | ".join(unknown),
        "targeting_summary": criteria.summary(),
    }

"""Truthful, offline source readiness checks for the manual research CLI."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def _env_values(base_dir: Path) -> dict[str, str]:
    values = dict(os.environ)
    for path in (Path(base_dir) / ".env", Path(base_dir) / "scripts" / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values.setdefault(key.strip(), value.strip())
    return values


def _configured(value: str | None) -> bool:
    return bool(value and value.strip() and not value.strip().lower().startswith(("your_", "replace_", "example_")))


def doctor(base_dir: Path) -> dict[str, Any]:
    """Return readiness without exposing any configured secrets or browser state."""
    base_dir = Path(base_dir)
    env = _env_values(base_dir)
    products_ok = (base_dir / "data" / "products.json").is_file()
    youtube_ready = _configured(env.get("YOUTUBE_API_KEY"))
    return {
        "mode": "manual_only",
        "products_registry": "ready" if products_ok else "missing",
        "sources": {
            "youtube": {"status": "ready" if youtube_ready else "needs_configuration", "reason": "YOUTUBE_API_KEY configured" if youtube_ready else "YOUTUBE_API_KEY is missing or placeholder"},
            "reddit": {"status": "public_fallback", "reason": "Arctic Shift public archive; availability is checked at task run time"},
            "web": {"status": "public_fallback", "reason": "Google News RSS; availability is checked at task run time"},
            "local_assets": {"status": "ready" if products_ok else "blocked", "reason": "Canonical repository index only"},
            "browser": {"status": "needs_user", "reason": "User logs into Chrome and imports explicit public-page captures; no cookies or tokens are read"},
            "amazon": {"status": "needs_user", "reason": "Queued for explicit browser capture"},
            "meta_ad_library": {"status": "needs_user", "reason": "Queued for explicit browser capture"},
        },
        "secrets_exposed": False,
    }

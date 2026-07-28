
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional


class CacheStore:
    """Simple file-based cache with TTL support.

    Cache entries are stored as JSON files keyed by a hash of the request URL.
    """

    def __init__(self, cache_dir: Optional[Path] = None, ttl_hours: float = 24.0):
        if cache_dir is None:
            cache_dir = Path(__file__).resolve().parents[1] / "data" / ".cache"
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ttl = timedelta(hours=ttl_hours)

    @staticmethod
    def _key(url: str) -> str:
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def get(self, url: str) -> Optional[dict]:
        import json
        path = self.cache_dir / f"{self._key(url)}.json"
        if not path.exists():
            return None
        try:
            with path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            cached_at = datetime.fromisoformat(data.get("_cached_at", "2000-01-01"))
            if datetime.now() - cached_at > self.ttl:
                path.unlink(missing_ok=True)
                return None
            return data.get("_payload")
        except Exception:
            path.unlink(missing_ok=True)
            return None

    def set(self, url: str, payload: dict) -> None:
        import json
        path = self.cache_dir / f"{self._key(url)}.json"
        data = {"_cached_at": datetime.now().isoformat(), "_payload": payload}
        with path.open("w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

    def clear_expired(self) -> int:
        import json

        removed = 0
        for f in self.cache_dir.glob("*.json"):
            try:
                with f.open("r", encoding="utf-8") as stream:
                    data = json.load(stream)
                cached_at = datetime.fromisoformat(data.get("_cached_at", "2000-01-01"))
                expired = datetime.now() - cached_at > self.ttl
            except Exception:
                expired = True
            if expired:
                f.unlink(missing_ok=True)
                removed += 1
        return removed

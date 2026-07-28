import json
from datetime import datetime, timedelta

from influencer_marketing_system.layer1_collection.screening.cache import CacheStore


def test_cache_keys_do_not_collide_for_dotted_and_underscored_handles(tmp_path):
    cache = CacheStore(tmp_path, ttl_hours=24)
    dotted = "profile:https://www.youtube.com/@foo.bar"
    underscored = "profile:https://www.youtube.com/@foo_bar"

    cache.set(dotted, {"creator": "foo.bar"})

    assert cache._key(dotted) != cache._key(underscored)
    assert cache.get(underscored) is None
    assert cache.get(dotted) == {"creator": "foo.bar"}


def test_clear_expired_works_with_hashed_cache_filenames(tmp_path):
    cache = CacheStore(tmp_path, ttl_hours=24)
    fresh_url = "profile:https://www.youtube.com/@fresh"
    expired_url = "profile:https://www.youtube.com/@expired"
    cache.set(fresh_url, {"creator": "fresh"})
    expired_path = tmp_path / f"{cache._key(expired_url)}.json"
    expired_path.write_text(
        json.dumps(
            {
                "_cached_at": (datetime.now() - timedelta(hours=25)).isoformat(),
                "_payload": {"creator": "expired"},
            }
        ),
        encoding="utf-8",
    )

    assert cache.clear_expired() == 1
    assert cache.get(fresh_url) == {"creator": "fresh"}
    assert not expired_path.exists()

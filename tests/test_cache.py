"""Unit tests for the in-memory TTLCache."""

from __future__ import annotations

import pytest

from hill_tool.core.cache import TTLCache


def test_ttl_cache_expiry_and_refresh() -> None:
    """Ensure cached items expire strictly after TTL using an injectable clock."""
    now = 100.0
    cache: TTLCache[str, int] = TTLCache(ttl_seconds=10.0, max_size=3, clock=lambda: now)

    cache.set("a", 1)
    assert cache.get("a") == 1
    assert len(cache) == 1

    now = 109.9
    assert cache.get("a") == 1

    now = 110.0
    assert cache.get("a") is None
    assert len(cache) == 0


def test_ttl_cache_lru_eviction() -> None:
    """Verify oldest least-recently-used entry is evicted when max_size is exceeded."""
    cache: TTLCache[str, str] = TTLCache(ttl_seconds=60.0, max_size=2, clock=lambda: 0.0)
    cache.set("first", "1")
    cache.set("second", "2")
    # Touch 'first' so 'second' becomes least recently used.
    assert cache.get("first") == "1"

    cache.set("third", "3")
    assert cache.get("second") is None
    assert cache.get("first") == "1"
    assert cache.get("third") == "3"

    cache.clear()
    assert len(cache) == 0


def test_ttl_cache_rejects_non_positive_limits() -> None:
    """Check invalid TTL or max_size raises ValueError."""
    with pytest.raises(ValueError, match="ttl_seconds"):
        TTLCache(ttl_seconds=0)
    with pytest.raises(ValueError, match="max_size"):
        TTLCache(max_size=0)

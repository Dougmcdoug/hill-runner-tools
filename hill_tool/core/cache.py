"""Lightweight in-memory TTL cache for API responses and computed results."""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Generic, TypeVar

K = TypeVar("K")
V = TypeVar("V")


class TTLCache(Generic[K, V]):
    """Simple bounded Least-Recently-Used (LRU) cache with time-to-live expiry.

    Uses a monotonic clock so system wall-clock adjustments cannot prematurely
    expire or immortalise cached entries.

    Attributes:
        ttl_seconds: Entry lifetime in seconds.
        max_size: Maximum number of entries retained before evicting oldest.
    """

    def __init__(
        self,
        ttl_seconds: float = 900.0,
        max_size: int = 512,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Initialise the cache.

        Args:
            ttl_seconds: Lifetime of each cached item in seconds.
            max_size: Maximum number of items stored simultaneously.
            clock: Monotonic clock function (injectable for deterministic tests).

        Raises:
            ValueError: If ``ttl_seconds <= 0`` or ``max_size <= 0``.
        """
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        if max_size <= 0:
            raise ValueError("max_size must be positive")

        self.ttl_seconds = ttl_seconds
        self.max_size = max_size
        self._clock = clock
        # Stores key -> (expiry_timestamp, value) in LRU order.
        self._store: OrderedDict[K, tuple[float, V]] = OrderedDict()

    def get(self, key: K) -> V | None:
        """Retrieve a value if present and not expired.

        Args:
            key: Cache lookup key.

        Returns:
            The cached value, or ``None`` if absent or expired.
        """
        entry = self._store.get(key)
        if entry is None:
            return None

        expires_at, value = entry
        if self._clock() >= expires_at:
            del self._store[key]
            return None

        # Refresh recency so frequently accessed items stay hot.
        self._store.move_to_end(key)
        return value

    def set(self, key: K, value: V, ttl_seconds: float | None = None) -> None:
        """Insert or update a cached item.

        Args:
            key: Cache key.
            value: Value to store.
            ttl_seconds: Optional per-entry TTL override in seconds.
        """
        ttl = self.ttl_seconds if ttl_seconds is None else ttl_seconds
        expires_at = self._clock() + ttl

        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = (expires_at, value)

        # Evict oldest entries if the cache exceeds max_size.
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)

    def clear(self) -> None:
        """Remove all entries from the cache."""
        self._store.clear()

    def __len__(self) -> int:
        """Return the number of non-expired entries currently stored."""
        now = self._clock()
        expired = [k for k, (exp, _) in self._store.items() if now >= exp]
        for k in expired:
            del self._store[k]
        return len(self._store)

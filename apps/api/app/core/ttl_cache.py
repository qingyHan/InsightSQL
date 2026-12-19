from __future__ import annotations

from collections import OrderedDict
from threading import Lock
from time import monotonic
from typing import Any


class TTLCache:
    def __init__(self, ttl_seconds: int, max_entries: int = 256) -> None:
        self._ttl_seconds = max(int(ttl_seconds or 0), 0)
        self._max_entries = max(int(max_entries or 0), 0)
        self._lock = Lock()
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        if self._ttl_seconds <= 0 or self._max_entries <= 0:
            return None
        now = monotonic()
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires_at, value = item
            if expires_at <= now:
                self._store.pop(key, None)
                return None
            return value

    def set(self, key: str, value: Any) -> Any:
        if self._ttl_seconds <= 0 or self._max_entries <= 0:
            return value
        now = monotonic()
        expires_at = now + self._ttl_seconds
        with self._lock:
            self._prune(now)
            if key in self._store:
                self._store.pop(key, None)
            self._store[key] = (expires_at, value)
            while len(self._store) > self._max_entries:
                self._store.popitem(last=False)
        return value

    def delete(self, key: str) -> None:
        with self._lock:
            self._store.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    def _prune(self, now: float) -> None:
        expired_keys = [key for key, (expires_at, _) in self._store.items() if expires_at <= now]
        for key in expired_keys:
            self._store.pop(key, None)

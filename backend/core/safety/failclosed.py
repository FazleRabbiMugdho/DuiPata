"""Fail-closed pre-gate & 60s in-process read cache (Stretch 14C)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.models.errors import ReadOnlyMode
from core.safety.guards.helpers import format_bst


@dataclass
class _CacheEntry:
    value: Any
    cached_at: datetime
    outage_since: datetime | None = None


_CACHE_LOCK = threading.Lock()
_READ_CACHE: dict[tuple[int, str], _CacheEntry] = {}


def clear_read_cache(store: Any | None = None) -> None:
    """Clear in-process read cache (for tests or forced reset)."""
    with _CACHE_LOCK:
        if store is None:
            _READ_CACHE.clear()
        else:
            sid = id(store)
            for k in [k for k in _READ_CACHE if k[0] == sid]:
                _READ_CACHE.pop(k, None)


def is_store_reachable(store: Any) -> bool:
    if store is None:
        return True
    try:
        return bool(store.ping())
    except ReadOnlyMode:
        return False
    except Exception:
        return False


def ensure_store_reachable(store: Any, now: datetime | None = None) -> None:
    if not is_store_reachable(store):
        since = format_bst(now) if now else "unknown time"
        raise ReadOnlyMode(
            f"read-only: state store unreachable since {since}",
            since_bst=since,
            reason="audit store ping failed",
        )


def read_with_cache(
    store: Any,
    now: datetime,
    cache_key: str,
    loader: Callable[[], Any],
    *,
    ttl_seconds: float = 60.0,
) -> Any:
    """
    Execute `loader` while AuditStore is healthy and populate the 60s in-process read cache.
    If AuditStore becomes unreachable (`ping()` fails), serve cached values for up to `ttl_seconds`
    before failing closed with 503 READ_ONLY_MODE.
    """
    key = (id(store), cache_key)
    if is_store_reachable(store):
        val = loader()
        with _CACHE_LOCK:
            _READ_CACHE[key] = _CacheEntry(value=val, cached_at=now, outage_since=None)
        return val

    with _CACHE_LOCK:
        entry = _READ_CACHE.get(key)
        if entry is not None:
            age_s = (now - entry.cached_at).total_seconds()
            if age_s <= ttl_seconds:
                if entry.outage_since is None:
                    entry.outage_since = now
                return entry.value
            since = format_bst(entry.outage_since or entry.cached_at)
        else:
            since = format_bst(now)

    raise ReadOnlyMode(
        f"read-only: state store unreachable since {since} (read cache expired)",
        since_bst=since,
        reason="audit store unreachable and read cache stale or empty",
    )

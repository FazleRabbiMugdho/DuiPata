"""Fail-closed pre-gate (Stretch 14C): refuse writes unless AuditStore is reachable."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.models.errors import ReadOnlyMode
from core.safety.guards.helpers import format_bst


def ensure_store_reachable(store: Any, now: datetime | None = None) -> None:
    if store is None:
        return
    try:
        ok = bool(store.ping())
    except ReadOnlyMode:
        ok = False
    if not ok:
        since = format_bst(now) if now else "unknown time"
        raise ReadOnlyMode(
            f"read-only: state store unreachable since {since}",
            since_bst=since,
            reason="audit store ping failed",
        )

"""Timezone & canonical hashing helpers shared inside core/safety (pure Python)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

BST = timezone(timedelta(hours=6))


def to_bst(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).astimezone(BST)
    return dt.astimezone(BST)


def format_bst(dt: datetime) -> str:
    b = to_bst(dt)
    return b.strftime("%H:%M BST")


def format_bst_full(dt: datetime) -> str:
    b = to_bst(dt)
    return b.strftime("%Y-%m-%d %H:%M:%S BST")


def canonical_args_hash(action: str, target: str, args: dict[str, Any]) -> str:
    blob = json.dumps(
        {"action": action, "target": target, "args": args}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def target_change_events(target: str, ctx_events: list[Any], attr_event: Any | None) -> list[Any]:
    """Return change events affecting `target` (`Kind/name` or `name`), sorted oldest -> newest."""
    kind, _, name = target.partition("/")
    if not name:
        kind, name = "", target
    seen: dict[str, Any] = {}
    all_evs = ([attr_event] if attr_event is not None else []) + list(ctx_events)
    for ev in all_evs:
        if ev is None:
            continue
        ev_name = getattr(ev, "object_name", None) or ""
        ev_kind = getattr(ev, "object_kind", None) or ""
        ev_path = getattr(ev, "path", None) or ""
        matches_name = ev_name == name or (name and name in ev_path)
        matches_kind = not kind or not ev_kind or ev_kind == kind
        if matches_name and matches_kind:
            seen[getattr(ev, "id", repr(ev))] = ev

    def _sort_key(ev: Any) -> datetime:
        ts = ev.last_touch() if hasattr(ev, "last_touch") else None
        return ts or datetime.min.replace(tzinfo=UTC)

    return sorted(seen.values(), key=_sort_key)

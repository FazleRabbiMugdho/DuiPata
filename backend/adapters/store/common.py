"""Helpers shared by the audit-store adapters."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from core.events import EventBase, parse_event

REQUEST_COLUMNS = (
    "id",
    "ts",
    "route",
    "service",
    "outcome",
    "attempt_number",
    "is_canary",
    "mesh_rejected",
    "latency_ms",
)
GROUPABLE = {"route", "service", "outcome", "attempt_number", "is_canary", "mesh_rejected", "latency_ms"}
OPS = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "ne": "<>"}


class ConcurrencyError(RuntimeError):
    """expected_seq did not match the stream head: another writer appended first."""

    def __init__(self, stream_id: str, expected: int, actual: int) -> None:
        super().__init__(f"stream {stream_id}: expected seq {expected}, found {actual}")
        self.stream_id, self.expected, self.actual = stream_id, expected, actual


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=_default)


def _default(o: Any) -> Any:
    if isinstance(o, datetime):
        return o.isoformat()
    if hasattr(o, "model_dump"):
        return o.model_dump(mode="json")
    raise TypeError(f"not serialisable: {type(o).__name__}")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def content_hash(kind: str, entity: str, payload: Any) -> str:
    return sha256(f"{kind}|{entity}|{canonical(payload)}")


def event_payload(ev: EventBase) -> dict[str, Any]:
    return json.loads(canonical(ev.payload))


def row_to_event(
    stream_id: str,
    type_: str,
    payload: dict[str, Any],
    actor: str,
    role: str,
    source: str,
    snap: str | None,
    ts: datetime,
) -> EventBase:
    return parse_event(
        {
            "stream_id": stream_id,
            "type": type_,
            "payload": payload,
            "actor": actor,
            "role": role,
            "decision_source": source,
            "config_snapshot_id": snap,
            "ts": ts,
        }
    )


def split_where(where: dict[str, Any] | None) -> list[tuple[str, str, Any]]:
    """{'attempt_number__gt': 1, 'route': '/v1/x'} -> [(col, op, value)], whitelisted columns only."""
    out: list[tuple[str, str, Any]] = []
    for key, val in (where or {}).items():
        col, _, op = key.partition("__")
        if col not in REQUEST_COLUMNS or (op and op not in OPS):
            raise ValueError(f"unsupported filter: {key}")
        out.append((col, op or "eq", val))
    return out

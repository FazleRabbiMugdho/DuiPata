"""§12 validation order: presence/type -> identifier resolution -> idempotency -> auth & approval -> state preconditions."""

from __future__ import annotations

import hashlib
import json
import threading
from typing import Any

from core.models.errors import IdempotencyKeyReused, NotFound, ValidationFailed

_LOCK_GUARD = threading.Lock()
_STORE_LOCKS: dict[int, threading.Lock] = {}


def store_lock(store: Any) -> threading.Lock:
    sid = id(store)
    with _LOCK_GUARD:
        lk = _STORE_LOCKS.get(sid)
        if lk is None:
            lk = threading.Lock()
            _STORE_LOCKS[sid] = lk
        return lk


def canonical_request_hash(body: dict[str, Any]) -> str:
    blob = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def require_non_empty(value: str | None, field: str) -> str:
    if not value or not value.strip():
        raise ValidationFailed(f"'{field}' must not be empty", field=field)
    return value.strip()


def resolve_incident_row(store: Any, incident_id: str) -> dict[str, Any]:
    for row in store.projection("incidents"):
        if row.get("id") == incident_id:
            return dict(row)
    raise NotFound(f"incident '{incident_id}' was not found", kind="incident", id=incident_id)


def resolve_plan_row(store: Any, incident_id: str, plan_id: str) -> dict[str, Any]:
    for row in store.projection("plans"):
        if row.get("id") == plan_id and row.get("incident_id") == incident_id:
            return dict(row)
    raise NotFound(f"plan '{plan_id}' for incident '{incident_id}' was not found", kind="plan", id=plan_id)


def check_idempotency(store: Any, key: str, body: dict[str, Any]) -> tuple[bool, dict[str, Any] | None, str]:
    """Step 3 of §12 validation order. Checked BEFORE state preconditions."""
    req_hash = canonical_request_hash(body)
    existing = store.idempotency_get(key)
    if existing is None:
        return False, None, req_hash
    if existing["request_hash"] != req_hash:
        raise IdempotencyKeyReused(
            f"idempotency key '{key}' was already used with a different request body",
            idempotency_key=key,
        )
    return True, dict(existing["response"]), req_hash

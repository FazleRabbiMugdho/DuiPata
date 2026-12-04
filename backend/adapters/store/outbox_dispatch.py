"""Track 3 store additions: corrections sync, sim_cluster_state, pull_requests, replay & atomic idempotency."""

from __future__ import annotations

import json
import os
import socket
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from core import projections
from core.command.projections_remediation import register_track3_reducers
from core.events import EventBase, incident_stream
from core.models import WorkerStatus
from core.models.errors import IdempotencyKeyReused
from core.projections import Projections
from core.safety import read_with_cache

_API_SEEN_CACHE: dict[tuple[int, str], float] = {}

_STORE_LOCKS_GUARD = threading.Lock()
_STORE_LOCKS: dict[int, threading.Lock] = {}


def _lock_for(store: Any) -> threading.Lock:
    sid = id(store)
    with _STORE_LOCKS_GUARD:
        lock = _STORE_LOCKS.get(sid)
        if lock is None:
            lock = threading.Lock()
            _STORE_LOCKS[sid] = lock
        return lock


def sync_corrections_from_stream(store: Any, incident_id: str) -> int:
    """Sync any `correction_recorded` events on `incident_id` into the SQL `corrections` table (or fallback state)."""
    events: list[EventBase] = store.read(incident_stream(incident_id))
    corr_events = [e for e in events if e.type == "correction_recorded"]  # type: ignore[attr-defined]
    if not corr_events:
        return 0

    if hasattr(store, "_tx"):
        from psycopg.types.json import Jsonb

        written = 0
        with store._tx() as cur:
            for ev in corr_events:
                p = ev.payload
                cid = p.get("correction_id") or f"COR-{ev.ts.strftime('%H%M%S')}"
                cur.execute(
                    "INSERT INTO corrections (id, incident_id, kind, pattern_key, before, after, rationale, actor, role, ts)"
                    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                    (
                        cid,
                        incident_id,
                        p.get("kind", "plan_edit"),
                        p.get("pattern_key", "unknown"),
                        Jsonb(p.get("before") or {}),
                        Jsonb(p.get("after") or {}),
                        p.get("note") or "",
                        ev.actor,
                        ev.role,
                        ev.ts,
                    ),
                )
                written += cur.rowcount
        return written

    existing = dict(store.platform_state_get("corrections") or {})
    written = 0
    for ev in corr_events:
        p = ev.payload
        cid = p.get("correction_id") or f"COR-{ev.ts.strftime('%H%M%S')}"
        if cid not in existing:
            existing[cid] = json.loads(
                json.dumps(
                    {
                        "id": cid,
                        "incident_id": incident_id,
                        "kind": p.get("kind", "plan_edit"),
                        "pattern_key": p.get("pattern_key", "unknown"),
                        "before": p.get("before") or {},
                        "after": p.get("after") or {},
                        "rationale": p.get("note") or "",
                        "actor": ev.actor,
                        "role": ev.role,
                        "ts": ev.ts.isoformat(),
                    }
                )
            )
            written += 1
    store.platform_state_set("corrections", existing)
    return written


def list_corrections(store: Any, incident_id: str | None = None) -> list[dict[str, Any]]:
    if hasattr(store, "_tx"):
        with store._tx() as cur:
            if incident_id:
                cur.execute(
                    "SELECT id, incident_id, kind, pattern_key, before, after, rationale, actor, role, ts"
                    " FROM corrections WHERE incident_id = %s ORDER BY ts",
                    (incident_id,),
                )
            else:
                cur.execute(
                    "SELECT id, incident_id, kind, pattern_key, before, after, rationale, actor, role, ts"
                    " FROM corrections ORDER BY ts"
                )
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
    rows = list((store.platform_state_get("corrections") or {}).values())
    if incident_id:
        rows = [r for r in rows if r.get("incident_id") == incident_id]
    return rows


def sim_state_get(store: Any, object_key: str) -> dict[str, Any] | None:
    if store is None:
        return None
    if hasattr(store, "_tx"):
        with store._tx() as cur:
            cur.execute(
                "SELECT object_key, service, state, revision, updated_at FROM sim_cluster_state WHERE object_key = %s",
                (object_key,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return {
                "object_key": row[0],
                "service": row[1],
                "state": dict(row[2] or {}),
                "revision": int(row[3]),
                "updated_at": row[4].isoformat() if hasattr(row[4], "isoformat") else row[4],
            }
    return store.platform_state_get(f"sim_cluster:{object_key}")


def sim_state_set(store: Any, object_key: str, service: str, state: dict[str, Any]) -> dict[str, Any]:
    clean = json.loads(json.dumps(state, default=str))
    if store is None:
        return {"object_key": object_key, "service": service, "state": clean, "revision": 1}
    if hasattr(store, "_tx"):
        from psycopg.types.json import Jsonb

        with store._tx() as cur:
            cur.execute(
                """
                INSERT INTO sim_cluster_state (object_key, service, state, revision, updated_at)
                VALUES (%s, %s, %s, 1, now())
                ON CONFLICT (object_key) DO UPDATE SET
                    service = EXCLUDED.service,
                    state = EXCLUDED.state,
                    revision = sim_cluster_state.revision + 1,
                    updated_at = now()
                RETURNING object_key, service, state, revision, updated_at
                """,
                (object_key, service, Jsonb(clean)),
            )
            row = cur.fetchone()
            return {
                "object_key": row[0],
                "service": row[1],
                "state": dict(row[2] or {}),
                "revision": int(row[3]),
                "updated_at": row[4].isoformat() if hasattr(row[4], "isoformat") else row[4],
            }
    prev = store.platform_state_get(f"sim_cluster:{object_key}") or {}
    rev = int(prev.get("revision", 0)) + 1
    rec = {"object_key": object_key, "service": service, "state": clean, "revision": rev}
    store.platform_state_set(f"sim_cluster:{object_key}", rec)
    return rec


def pr_upsert(store: Any, pr: dict[str, Any]) -> dict[str, Any]:
    clean = json.loads(json.dumps(pr, default=str))
    if store is None:
        return clean
    if hasattr(store, "_tx"):
        from psycopg.types.json import Jsonb

        with store._tx() as cur:
            cur.execute(
                """
                INSERT INTO pull_requests
                    (id, incident_id, plan_id, repo_path, branch, title, diff_summary, patch, ci_status, merged, merge_commit, conflict_reason, updated_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now())
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title,
                    diff_summary = EXCLUDED.diff_summary,
                    patch = EXCLUDED.patch,
                    ci_status = EXCLUDED.ci_status,
                    merged = EXCLUDED.merged,
                    merge_commit = EXCLUDED.merge_commit,
                    conflict_reason = EXCLUDED.conflict_reason,
                    updated_at = now()
                """,
                (
                    clean["id"],
                    clean["incident_id"],
                    clean.get("plan_id"),
                    clean.get("repo_path", ""),
                    clean.get("branch", ""),
                    clean.get("title", ""),
                    clean.get("diff_summary", ""),
                    Jsonb(clean.get("patch") or {}),
                    clean.get("ci_status", "passing"),
                    bool(clean.get("merged", False)),
                    clean.get("merge_commit"),
                    clean.get("conflict_reason"),
                ),
            )
        return clean
    store.platform_state_set(f"pull_requests:{clean['id']}", clean)
    return clean


def pr_list(store: Any, incident_id: str | None = None) -> list[dict[str, Any]]:
    if store is None:
        return []
    if hasattr(store, "_tx"):
        with store._tx() as cur:
            if incident_id:
                cur.execute(
                    "SELECT id, incident_id, plan_id, repo_path, branch, title, diff_summary, patch, ci_status, merged, merge_commit, conflict_reason"
                    " FROM pull_requests WHERE incident_id = %s ORDER BY created_at",
                    (incident_id,),
                )
            else:
                cur.execute(
                    "SELECT id, incident_id, plan_id, repo_path, branch, title, diff_summary, patch, ci_status, merged, merge_commit, conflict_reason"
                    " FROM pull_requests ORDER BY created_at"
                )
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
    all_prs = list((store.platform_state_prefix("pull_requests:") or {}).values())
    if incident_id:
        all_prs = [p for p in all_prs if p.get("incident_id") == incident_id]
    return all_prs


def rebuild_track3_views(store: Any) -> dict[str, int]:
    """Fold the full event log and populate plans_view, actions_view, and budgets_view."""
    register_track3_reducers()
    events = store.read_all()
    proj: Projections = {"incidents": {}, "plans": {}, "actions": {}, "budgets": {}}
    projections.apply(events, proj)
    for row in proj["plans"].values():
        store.projection_upsert("plans", dict(row))
    for row in proj["actions"].values():
        store.projection_upsert("actions", dict(row))
    for row in proj["budgets"].values():
        store.projection_upsert("budgets", dict(row))
    return {k: len(proj[k]) for k in ("incidents", "plans", "actions", "budgets")}


def atomic_idempotent_append(
    store: Any,
    *,
    key: str,
    req_hash: str,
    stream_id: str,
    response: dict[str, Any],
    build_write_fn: Callable[[], tuple[list[EventBase], list[dict[str, Any]], int]],
) -> tuple[bool, dict[str, Any]]:
    """
    Reserve an idempotency key atomically BEFORE appending events + outbox rows.
    If the key already exists (including under a 2-thread race), returns (True, stored_response)
    without emitting duplicate events or outbox rows. Raises IdempotencyKeyReused if hash mismatches.
    """
    with _lock_for(store):
        existing = store.idempotency_get(key)
        if existing is not None:
            if existing["request_hash"] != req_hash:
                raise IdempotencyKeyReused(
                    f"idempotency key '{key}' was already used with a different request body",
                    idempotency_key=key,
                )
            return True, dict(existing["response"])

        events, outbox_rows, expected_seq = build_write_fn()
        won = store.idempotency_put(key, req_hash, 200, response, stream_id)
        if not won:
            existing2 = store.idempotency_get(key)
            if existing2 is None:
                raise IdempotencyKeyReused("idempotency conflict during insert", idempotency_key=key)
            if existing2["request_hash"] != req_hash:
                raise IdempotencyKeyReused(
                    f"idempotency key '{key}' was already used with a different request body",
                    idempotency_key=key,
                )
            return True, dict(existing2["response"])

        if events or outbox_rows:
            store.append(stream_id, events, expected_seq=expected_seq, outbox_rows=outbox_rows)
        return False, response


def record_api_seen(
    store: Any, instance_name: str | None = None, *, now: datetime | None = None, throttle_s: float = 15.0
) -> None:
    """Throttled registration of this API instance into platform_state `api_seen:<instance>`."""
    if store is None:
        return
    inst = instance_name or os.environ.get("INSTANCE_NAME") or socket.gethostname()
    cur_dt = now or datetime.now(UTC)
    epoch = cur_dt.timestamp()
    ckey = (id(store), inst)
    last = _API_SEEN_CACHE.get(ckey, 0.0)
    if epoch - last < throttle_s:
        return
    try:
        if store.ping():
            store.platform_state_set(f"api_seen:{inst}", {"instance": inst, "seen_at": cur_dt.isoformat()})
            _API_SEEN_CACHE[ckey] = epoch
    except Exception:
        pass


def build_worker_status(store: Any, now: datetime) -> WorkerStatus:
    """Inspect worker_heartbeat, outbox_stats, and api_seen:* (using 60s fail-closed read cache)."""

    def _load() -> WorkerStatus:
        hb = store.platform_state_get("worker_heartbeat") or {}
        inst = hb.get("instance")
        hb_age: float | None = None
        if hb.get("ts"):
            hb_dt = datetime.fromisoformat(str(hb["ts"]))
            if hb_dt.tzinfo is None:
                hb_dt = hb_dt.replace(tzinfo=UTC)
            hb_age = max(0.0, round((now - hb_dt).total_seconds(), 2))

        stats = store.outbox_stats()
        seen_map = store.platform_state_prefix("api_seen:") or {}
        api_seen = sorted(
            str(v.get("instance") or k.split(":", 1)[-1]) for k, v in seen_map.items() if isinstance(v, dict)
        )
        return WorkerStatus(
            instance=inst,
            heartbeat_age_s=hb_age,
            queue_depth=int(stats.depth),
            oldest_age_s=stats.oldest_age_s,
            done=int(stats.done),
            failed=int(stats.failed),
            api_instances_seen=api_seen,
            sample=False,
        )

    return read_with_cache(store, now, "worker_status", _load)

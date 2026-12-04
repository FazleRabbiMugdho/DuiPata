"""Track 3 store additions: corrections table sync, sim_cluster_state, pull_requests, and outbox helpers."""

from __future__ import annotations

import json
from typing import Any

from core.events import EventBase, incident_stream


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

    # SqliteTestAuditStore fallback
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

"""AuditStore on PostgreSQL: events + outbox + idempotency ledger in one transaction, plus CQRS projections."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg import errors as pgerr
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from core import projections
from core.events import EventBase
from core.models.errors import ReadOnlyMode
from core.ports.types import BucketCount, OutboxStats

from .common import (
    GROUPABLE,
    OPS,
    REQUEST_COLUMNS,
    ConcurrencyError,
    canonical,
    content_hash,
    event_payload,
    row_to_event,
    split_where,
)

VIEWS = {
    "incidents": ("incidents_view", "id"),
    "plans": ("plans_view", "id"),
    "actions": ("actions_view", "id"),
    "budgets": ("budgets_view", "service, config_snapshot_id"),
}
JSON_COLS = {
    "attributed_cause",
    "blast_radius",
    "burn",
    "actions",
    "guard_verdicts",
    "before",
    "after",
    "by_incident",
}


def _jsonb(row: dict[str, Any]) -> dict[str, Any]:
    return {
        k: (Jsonb(json.loads(canonical(v))) if k in JSON_COLS and v is not None else v)
        for k, v in row.items()
    }


class PostgresAuditStore:
    def __init__(self, dsn: str | None = None, min_size: int = 1, max_size: int = 8) -> None:
        self.dsn = dsn or os.environ["DATABASE_URL"]
        self.pool = ConnectionPool(
            self.dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            kwargs={"row_factory": dict_row},
            timeout=5,
        )
        self.pool.open(wait=False)

    # ---- plumbing --------------------------------------------------------------------------------
    @contextmanager
    def _tx(self) -> Iterator[psycopg.Cursor[Any]]:
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                yield cur
        except (psycopg.OperationalError, psycopg.errors.ConnectionException, TimeoutError) as exc:
            raise ReadOnlyMode("audit store unreachable: failing closed", reason=str(exc)[:200]) from exc

    def ping(self) -> bool:
        try:
            with self._tx() as cur:
                cur.execute("SELECT 1")
                return True
        except ReadOnlyMode:
            return False

    def close(self) -> None:
        self.pool.close()

    # ---- events ----------------------------------------------------------------------------------
    def last_seq(self, stream_id: str) -> int:
        with self._tx() as cur:
            cur.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM events WHERE stream_id = %s", (stream_id,))
            return int(cur.fetchone()["s"])

    def append(
        self,
        stream_id: str,
        events: list[EventBase],
        expected_seq: int,
        outbox_rows: list[dict[str, Any]] | None = None,
    ) -> list[int]:
        return self.append_batch(
            [
                {
                    "stream_id": stream_id,
                    "events": events,
                    "expected_seq": expected_seq,
                    "outbox_rows": outbox_rows or [],
                }
            ]
        )

    def append_batch(self, batches: list[dict[str, Any]]) -> list[int]:
        """All streams, their outbox rows and the projection updates commit in ONE transaction."""
        ids: list[int] = []
        with self._tx() as cur:
            for b in batches:
                sid, events, expected = b["stream_id"], b["events"], b["expected_seq"]
                if any(e.stream_id != sid for e in events):
                    raise ValueError("every event must carry the batch stream_id")
                cur.execute("SELECT COALESCE(MAX(seq), 0) AS s FROM events WHERE stream_id = %s", (sid,))
                head = int(cur.fetchone()["s"])
                if head != expected:
                    raise ConcurrencyError(sid, expected, head)
                batch_ids: list[int] = []
                for i, ev in enumerate(events, start=1):
                    try:
                        cur.execute(
                            "INSERT INTO events (stream_id, seq, type, payload, actor, role, decision_source,"
                            " config_snapshot_id, ts) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                            (
                                sid,
                                expected + i,
                                ev.type,
                                Jsonb(event_payload(ev)),
                                ev.actor,
                                ev.role,  # type: ignore[attr-defined]
                                ev.decision_source,
                                ev.config_snapshot_id,
                                ev.ts,
                            ),
                        )
                    except pgerr.UniqueViolation as exc:
                        raise ConcurrencyError(sid, expected, head + 1) from exc
                    batch_ids.append(cur.fetchone()["id"])
                for row in b.get("outbox_rows") or []:
                    idx = min(int(row.get("event_index", len(batch_ids) - 1)), len(batch_ids) - 1)
                    cur.execute(
                        "INSERT INTO outbox (event_id, kind, payload, idempotency_key) VALUES (%s,%s,%s,%s)"
                        " ON CONFLICT (idempotency_key) DO NOTHING",
                        (batch_ids[idx], row["kind"], Jsonb(row.get("payload", {})), row["idempotency_key"]),
                    )
                self._project(cur, events, expected + len(events))
                ids.extend(batch_ids)
        return ids

    def read(self, stream_id: str) -> list[EventBase]:
        with self._tx() as cur:
            cur.execute("SELECT * FROM events WHERE stream_id = %s ORDER BY seq", (stream_id,))
            return [self._ev(r) for r in cur.fetchall()]

    def read_type(self, event_type: str, limit: int = 200) -> list[EventBase]:
        with self._tx() as cur:
            cur.execute("SELECT * FROM events WHERE type = %s ORDER BY id DESC LIMIT %s", (event_type, limit))
            return [self._ev(r) for r in cur.fetchall()]

    def read_all(self) -> list[EventBase]:
        with self._tx() as cur:
            cur.execute("SELECT * FROM events ORDER BY id")
            return [self._ev(r) for r in cur.fetchall()]

    @staticmethod
    def _ev(r: dict[str, Any]) -> EventBase:
        return row_to_event(
            r["stream_id"],
            r["type"],
            r["payload"],
            r["actor"],
            r["role"],
            r["decision_source"],
            r["config_snapshot_id"],
            r["ts"],
        )

    # ---- CQRS projections ------------------------------------------------------------------------
    def _project(self, cur: psycopg.Cursor[Any], events: list[EventBase], last_seq: int) -> None:
        """Fold events into *_view tables inside the append transaction (rows stay rebuildable)."""
        from core.command.projections_remediation import register_track3_reducers

        register_track3_reducers()
        touched_inc: dict[str, dict[str, Any]] = {}
        touched_plans: dict[str, dict[str, Any]] = {}
        touched_actions: dict[str, dict[str, Any]] = {}
        touched_budgets: dict[str, dict[str, Any]] = {}
        for ev in events:
            if not projections.reducers_for(ev.type):  # type: ignore[attr-defined]
                continue
            iid = ev.payload.get("incident_id")
            if iid and iid not in touched_inc:
                cur.execute("SELECT * FROM incidents_view WHERE id = %s FOR UPDATE", (iid,))
                touched_inc[iid] = cur.fetchone() or {}
            pid = ev.payload.get("plan_id") or (ev.payload.get("plan") or {}).get("id")
            if pid and pid not in touched_plans:
                cur.execute("SELECT * FROM plans_view WHERE id = %s FOR UPDATE", (pid,))
                touched_plans[pid] = cur.fetchone() or {}
            aid = ev.payload.get("action_id")
            if aid and aid not in touched_actions:
                cur.execute("SELECT * FROM actions_view WHERE id = %s FOR UPDATE", (aid,))
                touched_actions[aid] = cur.fetchone() or {}
            if ev.type in ("indicator_computed", "incident_resolved"):
                service = (
                    ev.payload.get("service") or (touched_inc.get(iid) or {}).get("service") or "payments-api"
                )
                snap = ev.payload.get("config_snapshot_id") or ev.config_snapshot_id or "default"
                bkey = f"{service}|{snap}"
                if bkey not in touched_budgets:
                    cur.execute(
                        "SELECT * FROM budgets_view WHERE service = %s AND config_snapshot_id = %s FOR UPDATE",
                        (service, snap),
                    )
                    touched_budgets[bkey] = cur.fetchone() or {}
            proj = {
                "incidents": {k: dict(v) for k, v in touched_inc.items() if v},
                "plans": {k: dict(v) for k, v in touched_plans.items() if v},
                "actions": {k: dict(v) for k, v in touched_actions.items() if v},
                "budgets": {k: dict(v) for k, v in touched_budgets.items() if v},
            }
            projections.apply([ev], proj)
            for k, v in proj["incidents"].items():
                touched_inc[k] = v
            for k, v in proj["plans"].items():
                touched_plans[k] = v
            for k, v in proj["actions"].items():
                touched_actions[k] = v
            for k, v in proj.get("budgets", {}).items():
                touched_budgets[k] = v
        for row in touched_inc.values():
            if row:
                row["last_seq"] = last_seq
                self.projection_upsert("incidents", row, cur=cur)
        for row in touched_plans.values():
            if row:
                row["last_seq"] = last_seq
                self.projection_upsert("plans", row, cur=cur)
        for row in touched_actions.values():
            if row:
                row["last_seq"] = last_seq
                self.projection_upsert("actions", row, cur=cur)
        for row in touched_budgets.values():
            if row:
                self.projection_upsert("budgets", row, cur=cur)

    def projection(self, name: str) -> list[dict[str, Any]]:
        table, _ = VIEWS[name]
        with self._tx() as cur:
            cur.execute(f"SELECT * FROM {table} ORDER BY updated_at DESC")  # noqa: S608 (whitelisted)
            return list(cur.fetchall())

    def projection_upsert(
        self, name: str, row: dict[str, Any], cur: psycopg.Cursor[Any] | None = None
    ) -> None:
        table, pk = VIEWS[name]
        row = _jsonb({k: v for k, v in row.items()})
        row.setdefault("updated_at", datetime.now(UTC))
        cols = list(row)
        sets = ", ".join(f"{c}=EXCLUDED.{c}" for c in cols if c not in pk.split(", "))
        sql = (
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)}) "  # noqa: S608
            f"ON CONFLICT ({pk}) DO UPDATE SET {sets}"
        )
        if cur is not None:
            cur.execute(sql, list(row.values()))
            return
        with self._tx() as c:
            c.execute(sql, list(row.values()))

    def rebuild_projections(self) -> int:
        """Truncate every *_view table and replay the whole event stream through the reducers."""
        from core.command.projections_remediation import register_track3_reducers

        register_track3_reducers()
        with self._tx() as cur:
            cur.execute("TRUNCATE incidents_view, plans_view, actions_view, budgets_view")
        events = self.read_all()
        proj = projections.apply(events)
        last: dict[str, int] = {}
        for ev in events:
            iid = ev.payload.get("incident_id")
            if iid:
                last[iid] = max(last.get(iid, 0), self._seq_of(ev))
        for iid, row in proj["incidents"].items():
            row["last_seq"] = last.get(iid, 0)
            self.projection_upsert("incidents", row)
        for row in proj["plans"].values():
            row["last_seq"] = last.get(row.get("incident_id", ""), 0)
            self.projection_upsert("plans", row)
        for row in proj["actions"].values():
            row["last_seq"] = last.get(row.get("incident_id", ""), 0)
            self.projection_upsert("actions", row)
        for row in proj.get("budgets", {}).values():
            self.projection_upsert("budgets", row)
        return len(proj["incidents"])

    def _seq_of(self, ev: EventBase) -> int:
        with self._tx() as cur:
            cur.execute("SELECT MAX(seq) AS s FROM events WHERE stream_id = %s", (ev.stream_id,))
            return int(cur.fetchone()["s"] or 0)

    # ---- idempotency ledger ----------------------------------------------------------------------
    def idempotency_get(self, key: str) -> dict[str, Any] | None:
        with self._tx() as cur:
            cur.execute("SELECT * FROM idempotency_keys WHERE key = %s", (key,))
            return cur.fetchone()

    def idempotency_put(
        self, key: str, request_hash: str, status_code: int, response: dict[str, Any], stream_id: str
    ) -> bool:
        with self._tx() as cur:
            cur.execute(
                "INSERT INTO idempotency_keys (key, request_hash, status_code, response, stream_id)"
                " VALUES (%s,%s,%s,%s,%s) ON CONFLICT (key) DO NOTHING",
                (key, request_hash, status_code, Jsonb(response), stream_id),
            )
            return cur.rowcount == 1

    # ---- platform state --------------------------------------------------------------------------
    def platform_state_get(self, key: str) -> Any:
        with self._tx() as cur:
            cur.execute("SELECT value FROM platform_state WHERE key = %s", (key,))
            r = cur.fetchone()
            return r["value"] if r else None

    def platform_state_set(self, key: str, value: Any) -> None:
        with self._tx() as cur:
            cur.execute(
                "INSERT INTO platform_state (key, value) VALUES (%s,%s)"
                " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
                (key, Jsonb(json.loads(canonical(value)))),
            )

    def platform_state_prefix(self, prefix: str) -> dict[str, Any]:
        with self._tx() as cur:
            cur.execute("SELECT key, value FROM platform_state WHERE key LIKE %s", (prefix + "%",))
            return {r["key"]: r["value"] for r in cur.fetchall()}

    # ---- outbox (claim / lease / mark; handlers live in worker/) ---------------------------------
    def outbox_stats(self) -> OutboxStats:
        with self._tx() as cur:
            cur.execute(
                "SELECT COUNT(*) FILTER (WHERE status IN ('pending','in_progress')) AS depth,"
                " EXTRACT(EPOCH FROM (now() - MIN(created_at) FILTER (WHERE status='pending'))) AS oldest,"
                " COUNT(*) FILTER (WHERE status='done') AS done,"
                " COUNT(*) FILTER (WHERE status='failed') AS failed,"
                " COUNT(*) FILTER (WHERE status='dead') AS dead FROM outbox"
            )
            r = cur.fetchone()
            return OutboxStats(
                depth=r["depth"],
                oldest_age_s=float(r["oldest"]) if r["oldest"] is not None else None,
                done=r["done"],
                failed=r["failed"],
                dead=r["dead"],
            )

    def outbox_insert(self, event_id: int, kind: str, payload: dict[str, Any], key: str) -> bool:
        with self._tx() as cur:
            cur.execute(
                "INSERT INTO outbox (event_id, kind, payload, idempotency_key) VALUES (%s,%s,%s,%s)"
                " ON CONFLICT (idempotency_key) DO NOTHING",
                (event_id, kind, Jsonb(payload), key),
            )
            return cur.rowcount == 1

    def outbox_claim(self, worker: str, limit: int = 10) -> list[dict[str, Any]]:
        """Rows are claimed with FOR UPDATE SKIP LOCKED, so two workers never take the same row."""
        with self._tx() as cur:
            cur.execute(
                "WITH c AS (SELECT id FROM outbox WHERE status = 'pending' ORDER BY created_at"
                " FOR UPDATE SKIP LOCKED LIMIT %s)"
                " UPDATE outbox o SET status='in_progress', locked_by=%s, locked_at=now(), attempts=o.attempts+1"
                " FROM c WHERE o.id = c.id RETURNING o.*",
                (limit, worker),
            )
            return list(cur.fetchall())

    def outbox_done(self, row_id: int) -> None:
        with self._tx() as cur:
            cur.execute(
                "UPDATE outbox SET status='done', dispatched_at=now(), locked_by=NULL, last_error=NULL"
                " WHERE id=%s",
                (row_id,),
            )

    def outbox_fail(self, row_id: int, error: str, max_attempts: int = 5) -> str:
        """Back to pending for retry; after max_attempts the row is dead (the caller escalates the incident)."""
        with self._tx() as cur:
            cur.execute(
                "UPDATE outbox SET status = CASE WHEN attempts >= %s THEN 'dead' ELSE 'pending' END,"
                " last_error=%s, locked_by=NULL, locked_at=NULL WHERE id=%s RETURNING status",
                (max_attempts, error[:500], row_id),
            )
            return cur.fetchone()["status"]

    def outbox_reclaim(self, lease_s: float = 30) -> int:
        """Rows stuck in_progress past the lease go back to pending: a killed worker's work resumes."""
        with self._tx() as cur:
            cur.execute(
                "UPDATE outbox SET status='pending', locked_by=NULL, locked_at=NULL"
                " WHERE status='in_progress' AND locked_at < now() - make_interval(secs => %s)",
                (lease_s,),
            )
            return cur.rowcount

    def outbox_event(self, event_id: int) -> EventBase | None:
        with self._tx() as cur:
            cur.execute("SELECT * FROM events WHERE id = %s", (event_id,))
            r = cur.fetchone()
            return self._ev(r) if r else None

    # ---- observations ----------------------------------------------------------------------------
    def put_observations(self, run_id: str, rows: list[dict[str, Any]]) -> int:
        """ON CONFLICT (run_id, content_hash) DO NOTHING: a replay or catch-up never double-counts."""
        n = 0
        with self._tx() as cur:
            for r in rows:
                ch = r.get("content_hash") or content_hash(r["kind"], r["entity"], r["payload"])
                cur.execute(
                    "INSERT INTO observations (id, run_id, source, kind, entity, window_start, window_end, payload,"
                    " content_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                    (
                        r["id"],
                        run_id,
                        r["source"],
                        r["kind"],
                        r["entity"],
                        r.get("window_start"),
                        r.get("window_end"),
                        Jsonb(json.loads(canonical(r["payload"]))),
                        ch,
                    ),
                )
                n += cur.rowcount
        return n

    def put_requests(self, run_id: str, rows: list[dict[str, Any]]) -> int:
        """COPY into a temp table, then INSERT ... ON CONFLICT DO NOTHING (COPY alone cannot dedupe)."""
        cols = ", ".join(REQUEST_COLUMNS)
        with self._tx() as cur:
            cur.execute(
                "CREATE TEMP TABLE _req (LIKE request_observations INCLUDING DEFAULTS) ON COMMIT DROP"
            )
            with cur.copy(f"COPY _req (run_id, {cols}) FROM STDIN") as cp:  # noqa: S608
                for r in rows:
                    cp.write_row([run_id] + [r.get(c) for c in REQUEST_COLUMNS])
            cur.execute(f"INSERT INTO request_observations SELECT * FROM _req ON CONFLICT DO NOTHING")  # noqa: F541
            return cur.rowcount

    def query_observations(
        self, run_id: str, kind: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        f = filters or {}
        if kind == "request":
            return self._query_requests(run_id, f)
        sql, args = (
            "SELECT id, entity, source, window_start, window_end, payload FROM observations WHERE run_id=%s AND kind=%s",
            [run_id, kind],
        )
        if "entity" in f:
            sql += " AND entity = %s"
            args.append(f["entity"])
        if "id" in f:
            sql += " AND id = %s"
            args.append(f["id"])
        if f.get("start"):
            sql += " AND (window_end IS NULL OR window_end >= %s)"
            args.append(f["start"])
        if f.get("end"):
            sql += " AND (window_start IS NULL OR window_start <= %s)"
            args.append(f["end"])
        sql += " ORDER BY window_start NULLS FIRST, id LIMIT %s OFFSET %s"
        args += [int(f.get("limit", 1000)), int(f.get("offset", 0))]
        with self._tx() as cur:
            cur.execute(sql, args)
            return list(cur.fetchall())

    def _query_requests(self, run_id: str, f: dict[str, Any]) -> list[dict[str, Any]]:
        where, args = ["run_id = %s"], [run_id]
        for col, op, val in split_where(
            {k: v for k, v in f.items() if k not in ("limit", "offset", "start", "end")}
        ):
            where.append(f"{col} {OPS[op]} %s")
            args.append(val)
        if f.get("start"):
            where.append("ts >= %s")
            args.append(f["start"])
        if f.get("end"):
            where.append("ts < %s")
            args.append(f["end"])
        with self._tx() as cur:
            cur.execute(
                f"SELECT * FROM request_observations WHERE {' AND '.join(where)} ORDER BY ts, id LIMIT %s OFFSET %s",  # noqa: S608
                [*args, int(f.get("limit", 1000)), int(f.get("offset", 0))],
            )
            return list(cur.fetchall())

    def aggregate_requests(
        self, run_id: str, group_by: list[str], where: dict[str, Any] | None = None
    ) -> list[BucketCount]:
        """SQL GROUP BY, so 30k rows aggregate in milliseconds. `group_by` also accepts 'minute'."""
        exprs = []
        for g in group_by:
            if g == "minute":
                exprs.append("date_trunc('minute', ts) AS minute")
            elif g in GROUPABLE:
                exprs.append(g)
            else:
                raise ValueError(f"cannot group by {g}")
        conds, args = ["run_id = %s"], [run_id]
        for col, op, val in split_where(where):
            conds.append(f"{col} {OPS[op]} %s")
            args.append(val)
        names = [e.split(" AS ")[-1] for e in exprs]
        sel = ", ".join(exprs + ["COUNT(*) AS n"])
        grp = f" GROUP BY {', '.join(str(i + 1) for i in range(len(exprs)))}" if exprs else ""
        with self._tx() as cur:
            cur.execute(f"SELECT {sel} FROM request_observations WHERE {' AND '.join(conds)}{grp}", args)  # noqa: S608
            return [BucketCount(bucket={n: r[n] for n in names}, count=r["n"]) for r in cur.fetchall()]

    # ---- config snapshots ------------------------------------------------------------------------
    def snapshot_put(self, snap_id: str, sha: str, kind: str, yaml_text: str, loaded_by: str) -> None:
        with self._tx() as cur:
            cur.execute(
                "INSERT INTO config_snapshots (id, sha256, kind, yaml, loaded_by) VALUES (%s,%s,%s,%s,%s)"
                " ON CONFLICT DO NOTHING",
                (snap_id, sha, kind, yaml_text, loaded_by),
            )

    # ---- readiness -------------------------------------------------------------------------------
    def applied_migrations(self) -> list[str]:
        with self._tx() as cur:
            cur.execute("SELECT to_regclass('schema_migrations') AS t")
            if cur.fetchone()["t"] is None:
                return []
            cur.execute("SELECT name FROM schema_migrations ORDER BY name")
            return [r["name"] for r in cur.fetchall()]

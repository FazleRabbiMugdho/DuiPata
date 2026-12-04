"""AuditStore, in memory, same interface as PostgresAuditStore. Tests only (no durability, no SKIP LOCKED)."""

from __future__ import annotations

import copy
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core import projections
from core.command.projections_remediation import register_track3_reducers
from core.events import EventBase
from core.ports.types import BucketCount, OutboxStats

from .common import GROUPABLE, REQUEST_COLUMNS, ConcurrencyError, content_hash, split_where

_CMP = {
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
    "gt": lambda a, b: a is not None and a > b,
    "gte": lambda a, b: a is not None and a >= b,
    "lt": lambda a, b: a is not None and a < b,
    "lte": lambda a, b: a is not None and a <= b,
}


class SqliteTestAuditStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.events: list[tuple[int, EventBase, int]] = []  # (id, event, seq)
        self.outbox: list[dict[str, Any]] = []
        self.idem: dict[str, dict[str, Any]] = {}
        self.obs: dict[str, dict[tuple[str, str], dict[str, Any]]] = {}
        self.obs_hash: set[tuple[str, str]] = set()
        self.req: dict[str, dict[str, dict[str, Any]]] = {}
        self.state: dict[str, Any] = {}
        self.views: dict[str, dict[str, dict[str, Any]]] = {
            "incidents": {},
            "plans": {},
            "actions": {},
            "budgets": {},
        }
        self._next_id = 1
        self._outbox_id = 1

    def ping(self) -> bool:
        return True

    def last_seq(self, stream_id: str) -> int:
        with self._lock:
            return max((s for _, e, s in self.events if e.stream_id == stream_id), default=0)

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
        with self._lock:
            for b in batches:  # validate every head first so the batch is all-or-nothing
                if any(e.stream_id != b["stream_id"] for e in b["events"]):
                    raise ValueError("every event must carry the batch stream_id")
                head = self.last_seq(b["stream_id"])
                if head != b["expected_seq"]:
                    raise ConcurrencyError(b["stream_id"], b["expected_seq"], head)
            out: list[int] = []
            for b in batches:
                ids: list[int] = []
                for i, ev in enumerate(b["events"], start=1):
                    self.events.append((self._next_id, ev, b["expected_seq"] + i))
                    ids.append(self._next_id)
                    self._next_id += 1
                for row in b.get("outbox_rows") or []:
                    if any(o["idempotency_key"] == row["idempotency_key"] for o in self.outbox):
                        continue
                    idx = min(int(row.get("event_index", len(ids) - 1)), len(ids) - 1)
                    self.outbox.append(
                        {
                            "id": self._outbox_id,
                            "event_id": ids[idx],
                            "kind": row["kind"],
                            "payload": row.get("payload", {}),
                            "idempotency_key": row["idempotency_key"],
                            "status": "pending",
                            "attempts": 0,
                            "locked_by": None,
                            "locked_at": None,
                            "created_at": datetime.now(UTC),
                            "last_error": None,
                        }
                    )
                    self._outbox_id += 1
                out.extend(ids)
            for table, rows in self._fold(b["events"] for b in batches).items():
                self.views[table].update(rows)
            return out

    def _fold(self, groups: Any) -> dict[str, dict[str, dict[str, Any]]]:
        register_track3_reducers()
        proj: dict[str, dict[str, dict[str, Any]]] = {
            "incidents": {k: copy.deepcopy(v) for k, v in self.views["incidents"].items()},
            "plans": {k: copy.deepcopy(v) for k, v in self.views["plans"].items()},
            "actions": {k: copy.deepcopy(v) for k, v in self.views["actions"].items()},
            "budgets": {
                f"{v['service']}|{v.get('config_snapshot_id', 'default')}": copy.deepcopy(v)
                for v in self.views["budgets"].values()
            },
        }
        for evs in groups:
            projections.apply(list(evs), proj)
        changed: dict[str, dict[str, dict[str, Any]]] = {}
        for view in ("incidents", "plans", "actions"):
            diff = {k: v for k, v in proj[view].items() if v != self.views[view].get(k)}
            if diff:
                changed[view] = diff
        b_diff = {
            v["service"]: v
            for v in proj.get("budgets", {}).values()
            if v != self.views["budgets"].get(v["service"])
        }
        if b_diff:
            changed["budgets"] = b_diff
        return changed

    def read(self, stream_id: str) -> list[EventBase]:
        with self._lock:
            return [
                e
                for _, e, _s in sorted(
                    (x for x in self.events if x[1].stream_id == stream_id), key=lambda x: x[2]
                )
            ]

    def read_type(self, event_type: str, limit: int = 200) -> list[EventBase]:
        with self._lock:
            return [e for _, e, _s in reversed(self.events) if e.type == event_type][:limit]  # type: ignore[attr-defined]

    def read_all(self) -> list[EventBase]:
        with self._lock:
            return [e for _, e, _s in self.events]

    def projection(self, name: str) -> list[dict[str, Any]]:
        return list(self.views[name].values())

    def projection_upsert(self, name: str, row: dict[str, Any], cur: Any = None) -> None:
        pk = "id" if name != "budgets" else "service"
        self.views[name][row[pk]] = dict(row)

    def rebuild_projections(self) -> int:
        register_track3_reducers()
        for v in self.views.values():
            v.clear()
        proj = projections.apply(self.read_all())
        for view in ("incidents", "plans", "actions"):
            self.views[view].update(proj.get(view, {}))
        for brow in proj.get("budgets", {}).values():
            self.views["budgets"][brow["service"]] = dict(brow)
        return len(proj["incidents"])

    def idempotency_get(self, key: str) -> dict[str, Any] | None:
        return self.idem.get(key)

    def idempotency_put(
        self, key: str, request_hash: str, status_code: int, response: dict[str, Any], stream_id: str
    ) -> bool:
        with self._lock:
            if key in self.idem:
                return False
            self.idem[key] = {
                "key": key,
                "request_hash": request_hash,
                "status_code": status_code,
                "response": response,
                "stream_id": stream_id,
            }
            return True

    def platform_state_get(self, key: str) -> Any:
        return self.state.get(key)

    def platform_state_set(self, key: str, value: Any) -> None:
        self.state[key] = value

    def platform_state_prefix(self, prefix: str) -> dict[str, Any]:
        return {k: v for k, v in self.state.items() if k.startswith(prefix)}

    def outbox_stats(self) -> OutboxStats:
        with self._lock:
            pend = [o for o in self.outbox if o["status"] == "pending"]
            now = datetime.now(UTC)
            oldest = max(((now - o["created_at"]).total_seconds() for o in pend), default=None)
            return OutboxStats(
                depth=sum(o["status"] in ("pending", "in_progress") for o in self.outbox),
                oldest_age_s=oldest,
                done=sum(o["status"] == "done" for o in self.outbox),
                failed=sum(o["status"] == "failed" for o in self.outbox),
                dead=sum(o["status"] == "dead" for o in self.outbox),
            )

    def outbox_claim(self, worker: str, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for o in sorted(
                (x for x in self.outbox if x["status"] == "pending"), key=lambda x: x["created_at"]
            )[:limit]:
                o.update(
                    status="in_progress",
                    locked_by=worker,
                    locked_at=datetime.now(UTC),
                    attempts=o["attempts"] + 1,
                )
                out.append(dict(o))
            return out

    def _row(self, row_id: int) -> dict[str, Any]:
        return next(o for o in self.outbox if o["id"] == row_id)

    def outbox_done(self, row_id: int) -> None:
        self._row(row_id).update(status="done", locked_by=None, last_error=None)

    def outbox_fail(self, row_id: int, error: str, max_attempts: int = 5) -> str:
        o = self._row(row_id)
        o.update(
            status="dead" if o["attempts"] >= max_attempts else "pending",
            last_error=error,
            locked_by=None,
            locked_at=None,
        )
        return o["status"]

    def outbox_reclaim(self, lease_s: float = 30) -> int:
        n = 0
        now = datetime.now(UTC)
        with self._lock:
            for o in self.outbox:
                if o["status"] == "in_progress" and (now - o["locked_at"]).total_seconds() > lease_s:
                    o.update(status="pending", locked_by=None, locked_at=None)
                    n += 1
        return n

    def outbox_event(self, event_id: int) -> EventBase | None:
        return next((e for i, e, _ in self.events if i == event_id), None)

    def put_observations(self, run_id: str, rows: list[dict[str, Any]]) -> int:
        n = 0
        with self._lock:
            for r in rows:
                ch = r.get("content_hash") or content_hash(r["kind"], r["entity"], r["payload"])
                if (run_id, ch) in self.obs_hash:
                    continue
                self.obs_hash.add((run_id, ch))
                self.obs.setdefault(run_id, {})[(r["kind"], r["id"])] = {**r, "content_hash": ch}
                n += 1
        return n

    def put_requests(self, run_id: str, rows: list[dict[str, Any]]) -> int:
        n = 0
        with self._lock:
            bucket = self.req.setdefault(run_id, {})
            for r in rows:
                if r["id"] not in bucket:
                    bucket[r["id"]] = {c: r.get(c) for c in REQUEST_COLUMNS}
                    n += 1
        return n

    def query_observations(
        self, run_id: str, kind: str, filters: dict[str, Any] | None = None
    ) -> list[dict[str, Any]]:
        f = filters or {}
        if kind == "request":
            rows = self._filter_requests(
                run_id, {k: v for k, v in f.items() if k not in ("limit", "offset", "start", "end")}
            )
            if f.get("start"):
                rows = [r for r in rows if r["ts"] >= f["start"]]
            if f.get("end"):
                rows = [r for r in rows if r["ts"] < f["end"]]
            rows.sort(key=lambda r: (r["ts"], r["id"]))
            off = int(f.get("offset", 0))
            return rows[off : off + int(f.get("limit", 1000))]
        rows = [r for (k, _), r in self.obs.get(run_id, {}).items() if k == kind]
        if "entity" in f:
            rows = [r for r in rows if r["entity"] == f["entity"]]
        if "id" in f:
            rows = [r for r in rows if r["id"] == f["id"]]
        return rows[int(f.get("offset", 0)) : int(f.get("offset", 0)) + int(f.get("limit", 1000))]

    def _filter_requests(self, run_id: str, where: dict[str, Any] | None) -> list[dict[str, Any]]:
        rows = list(self.req.get(run_id, {}).values())
        for col, op, val in split_where(where):
            rows = [r for r in rows if _CMP[op](r[col], val)]
        return rows

    def aggregate_requests(
        self, run_id: str, group_by: list[str], where: dict[str, Any] | None = None
    ) -> list[BucketCount]:
        counts: dict[tuple, int] = {}
        for r in self._filter_requests(run_id, where):
            key = tuple(
                r["ts"].replace(second=0, microsecond=0) if g == "minute" else r[g]
                for g in group_by
                if g == "minute" or g in GROUPABLE
            )
            counts[key] = counts.get(key, 0) + 1
        return [BucketCount(bucket=dict(zip(group_by, k, strict=True)), count=n) for k, n in counts.items()]

    def snapshot_put(self, *a: Any) -> None:
        return None

    def applied_migrations(self) -> list[str]:
        mig_dir = Path(__file__).resolve().parents[2] / "migrations"
        if mig_dir.is_dir():
            files = sorted(p.name for p in mig_dir.glob("*.sql"))
            if files:
                return files
        return ["001_init.sql"]

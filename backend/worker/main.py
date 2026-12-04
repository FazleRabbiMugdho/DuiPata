"""Outbox worker: heartbeat, claim with SKIP LOCKED, dispatch by kind, lease reclaim, periodic tasks.

At-least-once delivery: handlers are idempotent by key, so a killed worker's rows resume without a duplicate effect.
"""

from __future__ import annotations

import logging
import os
import signal
import socket
import time
from datetime import UTC, datetime
from typing import Any

import wiring
from core.events import make_event
from observability import metrics, otel

from . import handlers_attribution, handlers_observability, handlers_pipeline, handlers_remediation

log = logging.getLogger("duipata.worker")
TICK_S = 0.5
LEASE_S = 30
MAX_ATTEMPTS = 5
HANDLER_MODULES = (handlers_pipeline, handlers_observability, handlers_attribution, handlers_remediation)


def merged_handlers() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for m in HANDLER_MODULES:
        out.update(m.HANDLERS)
    return out


def merged_periodic() -> dict[str, tuple[float, Any]]:
    out: dict[str, tuple[float, Any]] = {}
    for m in HANDLER_MODULES:
        out.update(m.PERIODIC)
    return out


class Worker:
    def __init__(self, app: wiring.App, name: str | None = None) -> None:
        self.app = app
        self.store = app.ports.audit_store
        self.name = name or f"{os.environ.get('DUIPATA_INSTANCE', 'worker')}@{socket.gethostname()}"
        self.handlers = merged_handlers()
        self.periodic = merged_periodic()
        self._last_run: dict[str, float] = {}
        self._last_reclaim = 0.0
        self.stop = False

    def heartbeat(self) -> None:
        self.store.platform_state_set(
            "worker_heartbeat", {"instance": self.name, "ts": datetime.now(UTC).isoformat()}
        )
        metrics.WORKER_HEARTBEAT.set(time.time())

    def escalate_if_incident(self, row: dict[str, Any], error: str) -> None:
        iid = (row.get("payload") or {}).get("incident_id")
        if not iid:
            return
        stream = f"incident:{iid}"
        ev = make_event(
            "incident_escalated",
            stream,
            {
                "incident_id": iid,
                "run_id": row["payload"].get("run_id"),
                "reason": f"outbox row {row['id']} dead: {error}",
                "note": error[:200],
            },
            config_snapshot_id=self.app.config.snapshot_id,
        )
        self.store.append(stream, [ev], expected_seq=self.store.last_seq(stream))

    def process(self, row: dict[str, Any]) -> None:
        handler = self.handlers.get(row["kind"])
        try:
            if handler is None:
                raise LookupError(f"no handler registered for outbox kind '{row['kind']}'")
            handler(row, self.app)
            self.store.outbox_done(row["id"])
        except Exception as exc:  # noqa: BLE001 (any handler failure is retried, then dead-lettered)
            log.exception("outbox row %s failed", row["id"])
            if self.store.outbox_fail(row["id"], f"{type(exc).__name__}: {exc}", MAX_ATTEMPTS) == "dead":
                self.escalate_if_incident(row, str(exc))

    def tick(self) -> int:
        self.heartbeat()
        now = time.monotonic()
        if now - self._last_reclaim >= 5:
            self.store.outbox_reclaim(LEASE_S)
            self._last_reclaim = now
        rows = self.store.outbox_claim(self.name, 10)
        for row in rows:
            self.process(row)
        for name, (interval, fn) in self.periodic.items():
            if now - self._last_run.get(name, 0.0) >= interval:
                self._last_run[name] = now
                try:
                    fn(self.app)
                except Exception:  # noqa: BLE001
                    log.exception("periodic task %s failed", name)
        return len(rows)

    def run(self) -> None:
        log.info("worker %s started", self.name)
        while not self.stop:
            try:
                self.tick()
            except Exception:  # noqa: BLE001  (store down: keep looping, /ready reports it)
                log.exception("tick failed")
            time.sleep(TICK_S)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    otel.setup(None)  # JSON logs, tracer provider and the :9464 metrics endpoint
    w = Worker(wiring.get_app())
    signal.signal(signal.SIGTERM, lambda *_: setattr(w, "stop", True))
    w.run()


if __name__ == "__main__":
    main()

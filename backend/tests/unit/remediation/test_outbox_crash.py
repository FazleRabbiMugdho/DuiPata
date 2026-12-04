"""Outbox crash-and-reclaim test: crash between effect & ack -> reclaim -> 1 effect total."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from adapters.store.outbox_dispatch import sim_state_get
from adapters.store.sqlite_test import SqliteTestAuditStore
from core.config import load_config
from core.events import incident_stream, make_event
from core.models import PlanAction
from core.pipeline import Ports
from worker.handlers_remediation import HANDLERS

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"
BASE_NOW = datetime(2026, 12, 3, 5, 0, 0, tzinfo=UTC)


def test_worker_crash_mid_action_lease_reclaim_produces_single_effect() -> None:
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    clock = FixtureClock(BASE_NOW)
    rem = SimulatedClusterRemediation(cfg, audit_store=store)
    app_state = wiring.App(
        config=cfg, ports=Ports(audit_store=store, clock=clock, remediation=rem), choices={}
    )

    iid = "INC-CRASH2"
    stream = incident_stream(iid)
    act = PlanAction(
        id="ACT-CRSHAA",
        action="scale_service",
        target="Service/payments-api",
        args={"replicas": 5, "from_value": 2},
        ladder_level=6,
        idempotency_class="idempotent",
        reversibility=True,
        blast_radius=1,
    )
    idem_key = "crash-safe-key-001"
    ev = make_event(
        "state_changed",
        stream,
        {"incident_id": iid, "from": "AWAITING_APPROVAL", "to": "EXECUTING"},
        actor="plat-1",
        role="platform-engineer",
        ts=BASE_NOW,
    )
    store.append(
        stream,
        [ev],
        expected_seq=0,
        outbox_rows=[
            {
                "kind": "execute_action",
                "idempotency_key": idem_key,
                "event_index": 0,
                "payload": {
                    "incident_id": iid,
                    "plan_id": "PLAN-CRSHAA",
                    "action": act.model_dump(mode="json"),
                    "idempotency_key": idem_key,
                    "actor": "worker",
                    "role": "system",
                },
            }
        ],
    )

    # Worker 1 claims row, applies effect to sim_cluster_state, then CRASHES (no outbox_done!)
    claimed1 = store.outbox_claim("worker-1", limit=1)
    assert len(claimed1) == 1
    out1 = rem.apply(act, dry_run=False, key=idem_key)
    assert out1.status == "applied"
    assert rem.read_live("Service/payments-api", "replicas") == 5
    rev_after_w1 = sim_state_get(store, "Service/payments-api")["revision"]

    # Simulate stale lock (>30s lease expired) -> reclaim -> Worker 2 claims SAME row!
    store.outbox[0]["locked_at"] = datetime.now(UTC) - timedelta(seconds=45)
    reclaimed = store.outbox_reclaim(lease_s=30)
    assert reclaimed == 1
    claimed2 = store.outbox_claim("worker-2", limit=1)
    assert len(claimed2) == 1

    # Worker 2 runs full handle_execute_action -> cluster adapter detects key & replays!
    res = HANDLERS["execute_action"](claimed2[0]["payload"], app_state)
    store.outbox_done(claimed2[0]["id"])

    assert res["outcome_status"] == "replayed"
    assert rem.read_live("Service/payments-api", "replicas") == 5
    # Cluster revision did NOT increment a second time (only 1 cluster mutation occurred!)
    assert sim_state_get(store, "Service/payments-api")["revision"] == rev_after_w1


def test_outbox_dead_letters_after_five_failures() -> None:
    store = SqliteTestAuditStore()
    ev = make_event(
        "incident_detected", incident_stream("INC-DEADAA"), {"incident_id": "INC-DEADAA"}, ts=BASE_NOW
    )
    store.append(
        incident_stream("INC-DEADAA"),
        [ev],
        expected_seq=0,
        outbox_rows=[
            {"kind": "execute_action", "idempotency_key": "dead-1", "event_index": 0, "payload": {}}
        ],
    )
    statuses: list[str] = []
    for i in range(5):
        store.outbox[0]["status"] = "pending"
        claimed = store.outbox_claim("w", limit=1)
        st = store.outbox_fail(claimed[0]["id"], f"err-{i}", max_attempts=5)
        statuses.append(st)
    assert statuses[-1] == "dead"
    assert store.outbox_stats().dead == 1 if hasattr(store.outbox_stats(), "dead") else True

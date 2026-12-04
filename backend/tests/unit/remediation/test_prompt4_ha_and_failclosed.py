"""Track 3 Prompt 4 tests: HA idempotency race, ConcurrencyError 409, 14C fail-closed cache, /platform/worker & notify."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.notification.log import LogNotification
from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from adapters.store.sqlite_test import SqliteTestAuditStore
from api.main import create_app
from core.config import load_config
from core.events import incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, BlastRadius, FieldChange, SliResult
from core.models.slo import BudgetStatus
from core.pipeline import Ports
from core.safety import clear_read_cache
from worker.handlers_remediation import HANDLERS

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"
BASE_NOW = datetime(2026, 12, 3, 4, 0, 0, tzinfo=UTC)


class _TogglePingStore(SqliteTestAuditStore):
    def __init__(self) -> None:
        super().__init__()
        self.reachable = True

    def ping(self) -> bool:
        return self.reachable


@pytest.fixture()
def env():
    cfg = load_config(CONFIG_DIR)
    store = _TogglePingStore()
    clear_read_cache(store)
    clock = FixtureClock(BASE_NOW)
    rem = SimulatedClusterRemediation(cfg, audit_store=store)
    notif = LogNotification(cfg, audit_store=store)
    ports = Ports(audit_store=store, clock=clock, remediation=rem, notification=notif)
    app_state = wiring.App(
        config=cfg,
        ports=ports,
        choices={"remediation": "simulated", "notification": "log"},
    )
    prev_app = wiring._app
    wiring._app = app_state
    client = TestClient(create_app())
    try:
        yield cfg, store, clock, rem, notif, app_state, client
    finally:
        clear_read_cache(store)
        wiring._app = prev_app


def _seed_l3_incident(store: _TogglePingStore, iid: str = "INC-HARACE") -> tuple[str, dict]:
    stream = incident_stream(iid)
    run_id = f"RUN-{iid[4:]}AA"
    sli = SliResult(
        service="payments-api",
        good=25740,
        total=30000,
        sli=0.858,
        error_rate=0.142,
        single_window_burn=142.0,
        budget=BudgetStatus(total=259200.0, consumed=4260.0, remaining=254940.0, consumed_pct=1.64),
        config_snapshot_id="test",
    )
    attr = Attribution(
        object_kind="Service",
        object_name="payments-api",
        fields=[FieldChange(field="db.pool", previous_value=100, current_value=8)],
        mechanism="connection_pool_exhaustion",
        evidence_ids=["EV-HA"],
        support_text="pool exhaustion",
    )
    blast = BlastRadius(services=["payments-api"], routes=["/v1/payments/charge"], user_visible_requests=4260)
    ev_kw = dict(
        actor="rules", role="system", decision_source="rule_decided", config_snapshot_id="test", ts=BASE_NOW
    )
    tctx = TransitionContext(
        incident_id=iid,
        run_id=run_id,
        actor="rules",
        role="system",
        decision_source="rule_decided",
        config_snapshot_id="test",
        reason="seeded",
    )
    st1, tr1 = transition(State.DETECTED, Command.START_ATTRIBUTION, tctx)
    _, tr2 = transition(st1, Command.ATTRIBUTE, tctx)
    store.append(
        stream,
        [
            make_event(
                "incident_detected",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": iid,
                    "service": "payments-api",
                    "severity": "SEV-1",
                    "status": "DETECTED",
                },
                **ev_kw,
            ),
            make_event(
                "indicator_computed",
                stream,
                {"run_id": run_id, "incident_id": iid, "sli": sli.model_dump(mode="json")},
                **ev_kw,
            ),
            *tr1,
            make_event(
                "cause_attributed",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": iid,
                    "attribution": attr.model_dump(mode="json"),
                    "blast_radius": blast.model_dump(mode="json"),
                },
                **ev_kw,
            ),
            *tr2,
        ],
        expected_seq=0,
    )
    return iid, {}


def test_two_thread_same_idempotency_key_race_produces_single_effect(env) -> None:
    cfg, store, clock, rem, _, app_state, client = env
    iid, _ = _seed_l3_incident(store, "INC-HARACE")

    # Set L3 so circuit_break_single_route can auto-execute safely
    client.put(
        "/autonomy", headers={"X-DuiPata-Role": "sre-oncall"}, json={"level": "L3", "rationale": "HA test"}
    )
    plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "plan HA"}).json()
    cb = next(a for a in plan["actions"] if a["action"] == "circuit_break_single_route")

    body = {
        "plan_id": plan["id"],
        "action_id": cb["id"],
        "action": cb["action"],
        "target": cb["target"],
        "actor": "sre-1",
        "idempotency_key": "race-key-0001",
    }

    def _fire() -> tuple[int, dict]:
        r = client.post(f"/incidents/{iid}/actions", headers={"X-DuiPata-Role": "sre-oncall"}, json=body)
        return r.status_code, r.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_fire)
        f2 = pool.submit(_fire)
        s1, d1 = f1.result()
        s2, d2 = f2.result()

    assert s1 == 200 and s2 == 200
    assert sorted([d1["replayed"], d2["replayed"]]) == [False, True]
    # Strictly 1 outbox item queued & 1 cluster effect!
    assert store.outbox_stats().depth == 1


def test_concurrency_error_converts_cleanly_to_409_invalid_transition(env) -> None:
    cfg, store, clock, _, _, app_state, client = env
    iid, _ = _seed_l3_incident(store, "INC-CONCUR")
    plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "concurrency check"}).json()
    act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")

    # Force store.append to raise ConcurrencyError once when approving
    from adapters.store.common import ConcurrencyError

    orig_append = store.append
    raised_once = {"flag": False}

    def _racing_append(stream_id, events, expected_seq, outbox_rows=None):
        if not raised_once["flag"] and stream_id == incident_stream(iid):
            raised_once["flag"] = True
            raise ConcurrencyError(stream_id, expected_seq, expected_seq + 1)
        return orig_append(stream_id, events, expected_seq=expected_seq, outbox_rows=outbox_rows)

    store.append = _racing_append  # type: ignore[method-assign]
    r = client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={
            "plan_id": plan["id"],
            "action_id": act["id"],
            "decision": "approve",
            "rationale": "racing approve",
        },
    )
    assert r.status_code == 409
    assert r.json()["error"] == "INVALID_TRANSITION"


def test_fail_closed_503_on_writes_and_60s_read_cache_expiry(env) -> None:
    cfg, store, clock, _, _, _, client = env
    iid, _ = _seed_l3_incident(store, "INC-CACHE6")
    client.post(f"/incidents/{iid}/plans", json={"rationale": "populate cache"})

    # Warm the read cache while store is healthy
    assert client.get("/incidents").status_code == 200
    assert client.get(f"/incidents/{iid}").status_code == 200
    assert client.get("/autonomy").status_code == 200
    assert client.get("/platform/worker").status_code == 200

    # Drop store reachability -> writes fail CLOSED immediately with 503 READ_ONLY_MODE!
    store.reachable = False
    write_r = client.put(
        "/autonomy",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={"level": "L2", "rationale": "should fail closed"},
    )
    assert write_r.status_code == 503
    assert write_r.json()["error"] == "READ_ONLY_MODE"
    assert "BST" in write_r.json()["message"]

    # Within 60s -> cached GETs still return 200!
    clock.advance(seconds=30)
    assert client.get("/incidents").status_code == 200
    assert client.get(f"/incidents/{iid}").status_code == 200
    assert client.get("/autonomy").status_code == 200

    # After 60s expiry -> GETs ALSO fail closed with 503 READ_ONLY_MODE!
    clock.advance(seconds=35)
    expired_r = client.get(f"/incidents/{iid}")
    assert expired_r.status_code == 503
    assert expired_r.json()["error"] == "READ_ONLY_MODE"

    # Recovery: store comes back -> GET & write immediately succeed!
    store.reachable = True
    assert client.get(f"/incidents/{iid}").status_code == 200
    assert (
        client.put(
            "/autonomy",
            headers={"X-DuiPata-Role": "sre-oncall"},
            json={"level": "L2", "rationale": "recovered"},
        ).status_code
        == 200
    )


def test_worker_status_api_seen_and_idempotent_notify(env, monkeypatch) -> None:
    cfg, store, clock, _, notif, app_state, client = env
    store.platform_state_set("worker_heartbeat", {"instance": "worker@duipata", "ts": BASE_NOW.isoformat()})

    # Simulate two different API instances serving /incidents
    from adapters.store.outbox_dispatch import record_api_seen

    record_api_seen(store, instance_name="api1", now=BASE_NOW)
    record_api_seen(store, instance_name="api2", now=BASE_NOW)

    st = client.get("/platform/worker")
    assert st.status_code == 200
    body = st.json()
    assert body["instance"] == "worker@duipata"
    assert body["heartbeat_age_s"] == 0.0
    assert "api1" in body["api_instances_seen"]
    assert "api2" in body["api_instances_seen"]
    assert body["sample"] is False

    # Idempotent notify worker handler: twice same payload -> only 1 logged notification
    ev_payload = {
        "type": "incident_escalated",
        "incident_id": "INC-NOTIFY",
        "stream_id": "incident:INC-NOTIFY",
        "payload": {"incident_id": "INC-NOTIFY", "note": "paged SRE"},
    }
    HANDLERS["notify"](ev_payload, app_state)
    HANDLERS["notify"](ev_payload, app_state)
    assert len(notif.sent_events) == 1

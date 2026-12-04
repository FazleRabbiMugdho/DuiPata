"""Track 3 Prompt 2 tests: idempotent execution, outbox worker, verification, closure (1.64%), reopen/resume & history."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from adapters.store.sqlite_test import SqliteTestAuditStore
from api.main import create_app
from core.config import load_config
from core.events import incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, BlastRadius, ChangeEvent, FieldChange, SliResult
from core.models.slo import BudgetStatus
from core.pipeline import Ports
from worker.handlers_remediation import HANDLERS, check_approval_timeouts

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"
BASE_NOW = datetime(2026, 12, 2, 14, 5, 0, tzinfo=UTC)  # 20:05 BST


@pytest.fixture()
def env():
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    clock = FixtureClock(BASE_NOW)
    rem = SimulatedClusterRemediation(cfg, audit_store=store)
    ports = Ports(audit_store=store, clock=clock, remediation=rem)
    app_state = wiring.App(config=cfg, ports=ports, choices={"remediation": "simulated"})
    prev_app = wiring._app
    wiring._app = app_state
    client = TestClient(create_app())
    try:
        yield cfg, store, clock, rem, app_state, client
    finally:
        wiring._app = prev_app


def _drain_outbox(store: SqliteTestAuditStore, app_state: wiring.App) -> list[str]:
    handled: list[str] = []
    while True:
        claimed = store.outbox_claim("worker-test", limit=10)
        if not claimed:
            break
        for row in claimed:
            kind = row["kind"]
            if kind in HANDLERS:
                HANDLERS[kind](row["payload"], app_state)
                handled.append(kind)
            store.outbox_done(row["id"])
    return handled


def _seed_incident(
    store: SqliteTestAuditStore,
    *,
    incident_id: str,
    minutes_ago: int = 10,
    to_broken: bool = False,
) -> None:
    stream = incident_stream(incident_id)
    run_id = f"RUN-{incident_id[4:]}AA"
    change_ts = BASE_NOW - timedelta(minutes=minutes_ago)
    ce = ChangeEvent(
        id=f"CHG-{incident_id[4:]}",
        source="git",
        object_kind="DestinationRule",
        object_name="ledger-service",
        repository="infra/mesh",
        author="farhana.akter@kolapata.example",
        commit_sha="a1b2c3d4",
        message="tune http1MaxPendingRequests",
        committed_at=change_ts,
        merged_at=change_ts,
    )
    # Scenario A exact numbers: 4260 / 259200 = 1.64% consumed
    sli = SliResult(
        service="payments-api",
        reading="corrected",
        history_assumption="sustained",
        good=25740,
        total=30000,
        sli=0.858,
        error_rate=0.142,
        single_window_burn=142.0,
        budget=BudgetStatus(total=259200.0, consumed=4260.0, remaining=254940.0, consumed_pct=1.64),
        config_snapshot_id="test",
    )
    attr = Attribution(
        object_kind="DestinationRule",
        object_name="ledger-service",
        fields=[
            FieldChange(
                field="trafficPolicy.connectionPool.http.http1MaxPendingRequests",
                previous_value="0" if to_broken else "1024",
                current_value="8",
            )
        ],
        mechanism="pending_queue_overflow",
        intent="accidental",
        change_event=ce,
        evidence_ids=["EV-A1"],
        support_text="queue cap dropped to 8",
    )
    blast = BlastRadius(services=["payments-api"], routes=["/v1/payments/charge"], user_visible_requests=4260)
    ev_kw = dict(
        actor="rules", role="system", decision_source="rule_decided", config_snapshot_id="test", ts=BASE_NOW
    )
    tctx = TransitionContext(
        incident_id=incident_id,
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
                    "incident_id": incident_id,
                    "service": "payments-api",
                    "severity": "SEV-1",
                    "status": "DETECTED",
                    "scenario_context": {},
                    "change_events": [ce.model_dump(mode="json")],
                },
                **ev_kw,
            ),
            make_event(
                "indicator_computed",
                stream,
                {"run_id": run_id, "incident_id": incident_id, "sli": sli.model_dump(mode="json")},
                **ev_kw,
            ),
            *tr1,
            make_event(
                "cause_attributed",
                stream,
                {
                    "run_id": run_id,
                    "incident_id": incident_id,
                    "attribution": attr.model_dump(mode="json"),
                    "blast_radius": blast.model_dump(mode="json"),
                },
                **ev_kw,
            ),
            *tr2,
        ],
        expected_seq=0,
    )


def test_scenario_a_execute_verify_close_reopen_and_idempotency(env) -> None:
    cfg, store, clock, rem, app_state, client = env
    iid = "INC-EXAAAA"
    _seed_incident(store, incident_id=iid, minutes_ago=10)

    plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "plan recovery"}).json()
    plan_id = plan["id"]
    act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")

    # Attempting closure before verification -> 409 VERIFICATION_REQUIRED + audit event
    no_ver = client.post(
        f"/incidents/{iid}/closure",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"recovery": "recovered", "rationale": "trying premature close"},
    )
    assert no_ver.status_code == 409
    assert no_ver.json()["error"] == "VERIFICATION_REQUIRED"
    assert any(e.type == "closure_refused" for e in store.read(incident_stream(iid)))

    # Attempting POST /actions before approval -> 409 RECENT_HUMAN_CHANGE
    pre_exec = client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={
            "plan_id": plan_id,
            "action_id": act["id"],
            "action": act["action"],
            "target": act["target"],
            "actor": "sre-1",
            "idempotency_key": "idem-unapproved-1",
        },
    )
    assert pre_exec.status_code == 409
    assert pre_exec.json()["error"] == "RECENT_HUMAN_CHANGE"

    # Approve exact args
    appr = client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "plat-1"},
        json={"plan_id": plan_id, "action_id": act["id"], "decision": "approve", "rationale": "safe revert"},
    )
    assert appr.status_code == 200
    assert appr.json()["status"] == State.EXECUTING.value

    # Dispatch via POST /actions -> queued via same-tx outbox
    exec_body = {
        "plan_id": plan_id,
        "action_id": act["id"],
        "action": act["action"],
        "target": act["target"],
        "actor": "sre-1",
        "idempotency_key": "idem-a-1",
    }
    exec_r = client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json=exec_body,
    )
    assert exec_r.status_code == 200
    assert exec_r.json()["status"] == "queued"

    # Worker runs execute_action -> verify_after
    ran = _drain_outbox(store, app_state)
    assert ran == ["execute_action", "verify_after"]
    assert rem.read_live(act["target"], "trafficPolicy.connectionPool.http.http1MaxPendingRequests") == "1024"

    # Close -> RESOLVED with 1.64% budget persisted
    closed = client.post(
        f"/incidents/{iid}/closure",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"recovery": "recovered", "rationale": "SLI green & cause removed"},
    )
    assert closed.status_code == 200, (
        closed.json(),
        [e.type for e in store.read(incident_stream(iid))],
        [e.payload.get("verification") for e in store.read(incident_stream(iid)) if "verif" in e.type],
    )
    cdata = closed.json()
    assert cdata["status"] == State.RESOLVED.value
    assert cdata["budget_consumed"] == 4260.0
    assert cdata["budget_consumed_pct"] == 1.64
    budgets = store.projection("budgets")
    assert any(b["consumed"] == 4260.0 and b["service"] == "payments-api" for b in budgets), budgets

    # Idempotency replay AFTER RESOLVED -> still 200 + Idempotent-Replay: true (zero new outbox rows)
    replay_r = client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json=exec_body,
    )
    assert replay_r.status_code == 200
    assert replay_r.headers.get("Idempotent-Replay") == "true"
    assert replay_r.json()["replayed"] is True
    stats = store.outbox_stats()
    assert stats.depth == 0 and stats.done == 2

    # Key reuse with DIFFERENT body -> 422 IDEMPOTENCY_KEY_REUSED
    reuse_r = client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={**exec_body, "actor": "different-actor"},
    )
    assert reuse_r.status_code == 422
    assert reuse_r.json()["error"] == "IDEMPOTENCY_KEY_REUSED"

    # Reopen preserves closure & budgets; GET /history returns chronological trail
    reop = client.post(
        f"/incidents/{iid}/reopen",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"reason": "late spike check"},
    )
    assert reop.status_code == 200
    assert reop.json()["status"] == State.ATTRIBUTING.value
    hist = client.get(f"/history/{iid}").json()
    types = [h["type"] for h in hist]
    assert "incident_resolved" in types
    assert "incident_reopened" in types
    assert [h["seq"] for h in hist] == list(range(1, len(hist) + 1))

    # Plan & action-scoped history also work
    assert len(client.get(f"/history/{plan_id}").json()) >= 1
    assert len(client.get(f"/history/{act['id']}").json()) >= 1


def test_scenario_h_second_failure_escalates_and_resume(env) -> None:
    cfg, store, _, _, app_state, client = env
    iid = "INC-HHHHH2"
    # Seed broken previous revision (0)
    _seed_incident(store, incident_id=iid, minutes_ago=120, to_broken=True)

    # Set L3 so circuit_break or direct action can proceed
    client.put(
        "/autonomy", headers={"X-DuiPata-Role": "sre-oncall"}, json={"level": "L2", "rationale": "test H"}
    )
    plan = client.post(
        f"/incidents/{iid}/plans", json={"actions": ["open_revert_pr"], "rationale": "revert to rev 0"}
    ).json()
    act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")

    client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "plat-1"},
        json={
            "plan_id": plan["id"],
            "action_id": act["id"],
            "decision": "approve",
            "rationale": "try prior rev",
        },
    )
    client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={
            "plan_id": plan["id"],
            "action_id": act["id"],
            "action": act["action"],
            "target": act["target"],
            "actor": "sre-1",
            "idempotency_key": "idem-h-1",
        },
    )
    _drain_outbox(store, app_state)
    # 1st failure returned incident to PLANNING
    inc1 = client.get(f"/incidents/{iid}").json()["incident"]
    assert inc1["status"] == State.PLANNING.value

    # 2nd attempt & failure -> worker escalates on 2nd failure!
    plan2 = client.post(
        f"/incidents/{iid}/plans", json={"actions": ["open_revert_pr"], "rationale": "2nd try"}
    ).json()
    act2 = next(a for a in plan2["actions"] if a["action"] == "open_revert_pr")
    # Put into EXECUTING via approve
    client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={
            "plan_id": plan2["id"],
            "action_id": act2["id"],
            "decision": "approve",
            "rationale": "approve 2nd try",
        },
    )
    ver2 = client.post(
        f"/incidents/{iid}/verification",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={"outcome": "not_recovered", "rationale": "error rate still high after 2nd attempt"},
    )
    assert ver2.status_code == 200, ver2.json()
    assert ver2.json()["escalated"] is True
    assert ver2.json()["status"] == State.ESCALATED.value

    # Resume -> PLANNING preserving escalation reason
    resumed = client.post(
        f"/incidents/{iid}/resume",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={"reason": "manual patch ready"},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == State.PLANNING.value
    assert "2nd" in resumed.json()["previous_escalation_reason"]


def test_approval_timeout_escalates_never_approves(env) -> None:
    cfg, store, clock, _, app_state, client = env
    iid = "INC-TIMEOU"
    _seed_incident(store, incident_id=iid, minutes_ago=5)
    client.post(f"/incidents/{iid}/plans", json={"rationale": "trigger approval hold"})

    assert client.get(f"/incidents/{iid}").json()["incident"]["status"] == State.AWAITING_APPROVAL.value

    # Advance clock past approval timeout
    clock.advance(minutes=cfg.agent.approvals.timeout_minutes + 1)
    escalated = check_approval_timeouts(app_state)
    assert iid in escalated

    inc_after = client.get(f"/incidents/{iid}").json()["incident"]
    assert inc_after["status"] == State.ESCALATED.value
    ev_types = [e.type for e in store.read(incident_stream(iid))]
    assert "approval_timed_out" in ev_types
    assert "approval_granted" not in ev_types

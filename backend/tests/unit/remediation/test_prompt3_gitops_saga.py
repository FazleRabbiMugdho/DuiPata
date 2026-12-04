"""Track 3 Prompt 3 tests: GitPrRemediation, Saga resume/compensation, Argo/Flux sync, G + 3 variants, and M hold."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.remediation.git_pr import GitPrRemediation
from adapters.store.sqlite_test import SqliteTestAuditStore
from api.main import create_app
from core.config import load_config
from core.events import incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, BlastRadius, ChangeEvent, FieldChange, Plan, SliResult
from core.models.slo import BudgetStatus
from core.pipeline import Ports
from core.verify import evaluate_hold
from worker.handlers_remediation import HANDLERS, tick_all_controllers

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"
BASE_NOW = datetime(2026, 12, 3, 1, 40, 0, tzinfo=UTC)  # 07:40 BST


@pytest.fixture()
def env(tmp_path: Path):
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    clock = FixtureClock(BASE_NOW)
    rem = GitPrRemediation(cfg, audit_store=store, root_dir=tmp_path / "git-sim")
    ports = Ports(audit_store=store, clock=clock, remediation=rem)
    app_state = wiring.App(config=cfg, ports=ports, choices={"remediation": "git_pr"})
    prev_app = wiring._app
    wiring._app = app_state
    client = TestClient(create_app())
    try:
        yield cfg, store, clock, rem, app_state, client, tmp_path
    finally:
        wiring._app = prev_app


def _drain_outbox(store: SqliteTestAuditStore, app_state: wiring.App) -> list[str]:
    handled: list[str] = []
    for row in store.outbox_claim("worker-t3-p3", limit=20):
        kind = row["kind"]
        if kind in HANDLERS:
            HANDLERS[kind](row["payload"], app_state)
            handled.append(kind)
        store.outbox_done(row["id"])
    return handled


def _seed_gitops_incident(
    store: SqliteTestAuditStore,
    *,
    incident_id: str,
    run_id: str,
    target_kind: str = "DestinationRule",
    target_name: str = "ledger-service",
    mechanism: str = "connection_pool_exhaustion",
    fields: list[FieldChange] | None = None,
    change_events: list[ChangeEvent] | None = None,
    scenario_context: dict | None = None,
    minutes_ago: int = 90,
) -> None:
    stream = incident_stream(incident_id)
    ce_list = list(change_events or [])
    primary_ce = ce_list[0] if ce_list else None
    attr = Attribution(
        object_kind=target_kind,
        object_name=target_name,
        fields=fields
        or [
            FieldChange(
                field="trafficPolicy.connectionPool.tcp.maxConnections", previous_value=200, current_value=20
            )
        ],
        mechanism=mechanism,
        intent="accidental",
        change_event=primary_ce,
        evidence_ids=["EV-G1"],
        support_text="Git manifest regression",
    )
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
                    "scenario_context": scenario_context or {},
                    "change_events": [c.model_dump(mode="json") for c in ce_list],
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


def test_gitops_revert_conflict_preserves_emergency_commit_and_bare_repo(env) -> None:
    cfg, store, clock, rem, app_state, client, _ = env
    iid = "INC-GITCNF"
    run_id = "RUN-GITCNF22"
    target = "DestinationRule/ledger-service"

    # Seed bare repo with regression commit a41f9c2 then emergency commit CHG-2207
    culprit_sha = rem.commit_manifest_change(
        run_id=run_id,
        target=target,
        field="trafficPolicy.connectionPool.tcp.maxConnections",
        value=20,
        message="hotfix: cap ledger upstream connections",
    )
    em_sha = rem.commit_manifest_change(
        run_id=run_id,
        target=target,
        field="trafficPolicy.connectionPool.http.http1MaxPendingRequests",
        value=10,
        message="EMERGENCY-1142: cap ledger queue; CHG-2207",
    )

    ce_culprit = ChangeEvent(
        id="CHG-A41F",
        source="git",
        object_kind="DestinationRule",
        object_name="ledger-service",
        repository="infra/mesh",
        path="destinationrules/ledger-service.yaml",
        field="trafficPolicy.connectionPool.tcp.maxConnections",
        previous_value=200,
        current_value=20,
        commit_sha=culprit_sha,
        author="farhana.akter@kolapata.example",
        committed_at=BASE_NOW - timedelta(hours=3),
    )
    ce_emergency = ChangeEvent(
        id="CHG-2207",
        source="git",
        object_kind="DestinationRule",
        object_name="ledger-service",
        repository="infra/mesh",
        path="destinationrules/ledger-service.yaml",
        field="trafficPolicy.connectionPool.http.http1MaxPendingRequests",
        previous_value=1024,
        current_value=10,
        commit_sha=em_sha,
        is_emergency=True,
        change_record="CHG-2207",
        message="EMERGENCY-1142: cap ledger queue",
        committed_at=BASE_NOW - timedelta(hours=2, minutes=50),
    )
    sc_ctx = {
        "controllers": [
            {
                "name": "argocd",
                "app": "infra-mesh",
                "path": "infra/mesh",
                "auto_sync": True,
                "self_heal": True,
            }
        ]
    }
    _seed_gitops_incident(
        store,
        incident_id=iid,
        run_id=run_id,
        change_events=[ce_culprit, ce_emergency],
        scenario_context=sc_ctx,
    )

    # Plan automatically chooses field_level_change preserving CHG-2207
    plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "detect revert conflict"}).json()
    fl = next(a for a in plan["actions"] if a["action"] == "field_level_change")
    assert fl["args"]["field_level_only"] is True
    assert "CHG-2207" in fl["args"]["preserved_records"]

    # Approve and execute -> Saga opens PR, CI passes, merges PR, syncs controller
    client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={
            "plan_id": plan["id"],
            "action_id": fl["id"],
            "decision": "approve",
            "rationale": "preserve emergency",
        },
    )
    client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={
            "plan_id": plan["id"],
            "action_id": fl["id"],
            "action": fl["action"],
            "target": fl["target"],
            "actor": "sre-1",
            "idempotency_key": "idem-gitcnf-1",
        },
    )
    _drain_outbox(store, app_state)  # execute_action runs Saga
    _drain_outbox(store, app_state)  # verify_after runs after sync_confirmed

    # Verify bare Git repo main has tcp.maxConnections=200 AND preserved http1MaxPendingRequests=10!
    manifest = rem.read_manifest(target, run_id=run_id)
    assert manifest["trafficPolicy"]["connectionPool"]["tcp"]["maxConnections"] == 200
    assert manifest["trafficPolicy"]["connectionPool"]["http"]["http1MaxPendingRequests"] == 10

    ev_types = [e.type for e in store.read(incident_stream(iid))]
    assert "pr_opened" in ev_types
    assert "pr_merged" in ev_types
    assert "sync_confirmed" in ev_types
    assert "saga_step_completed" in ev_types
    assert "recovery_verified" in ev_types


def test_saga_resume_after_crash_and_reverse_compensation(env) -> None:
    cfg, store, clock, rem, app_state, client, _ = env
    # Part 1: Crash mid-saga (after await_ci, before merge_pr) -> resume skips open_pr & completes merge cleanly
    iid = "INC-SAGARS"
    run_id = "RUN-SAGARS22"
    ce = ChangeEvent(
        id="CHG-S1",
        source="git",
        object_kind="DestinationRule",
        object_name="ledger-service",
        repository="infra/mesh",
        field="trafficPolicy.connectionPool.tcp.maxConnections",
        previous_value=200,
        current_value=20,
        commit_sha="1234abc",
        committed_at=BASE_NOW - timedelta(hours=3),
    )
    _seed_gitops_incident(
        store,
        incident_id=iid,
        run_id=run_id,
        change_events=[ce],
        scenario_context={"controllers": [{"name": "argocd", "path": "infra/mesh", "self_heal": True}]},
    )
    plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "saga test"}).json()
    act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")
    client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": plan["id"], "action_id": act["id"], "decision": "approve", "rationale": "ok"},
    )

    payload = {
        "incident_id": iid,
        "run_id": run_id,
        "plan_id": plan["id"],
        "plan": plan,
        "action": act,
        "saga_id": "SAGA-CRASHT2",
        "scenario_context": {"controllers": [{"name": "argocd", "path": "infra/mesh", "self_heal": True}]},
        "max_steps": 2,  # Simulates worker crash after open_pr + await_ci
    }
    res1 = HANDLERS["saga_step"](payload, app_state)
    assert len(res1["completed_step_ids"]) == 2
    assert res1["status"] == "running"

    # Resume full saga -> completes merge_pr & await_sync with no duplicate PR!
    res2 = HANDLERS["saga_step"]({**payload, "max_steps": None}, app_state)
    assert res2["status"] == "completed"
    assert len(res2["completed_step_ids"]) == 4

    # Part 2: Inject merge failure -> reverse compensation + ESCALATED!
    iid_fail = "INC-SAGACP"
    _seed_gitops_incident(store, incident_id=iid_fail, run_id="RUN-SAGACP22", change_events=[ce])
    plan_f = client.post(f"/incidents/{iid_fail}/plans", json={"rationale": "comp test"}).json()
    act_f = next(a for a in plan_f["actions"] if a["action"] == "open_revert_pr")
    client.post(
        f"/incidents/{iid_fail}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": plan_f["id"], "action_id": act_f["id"], "decision": "approve", "rationale": "ok"},
    )
    res_f = HANDLERS["saga_step"](
        {
            "incident_id": iid_fail,
            "run_id": "RUN-SAGACP22",
            "plan_id": plan_f["id"],
            "plan": plan_f,
            "action": act_f,
            "saga_id": "SAGA-FAILCP2",
            "inject_merge_failure": True,
        },
        app_state,
    )
    assert res_f["status"] == "failed_compensated"
    assert len(res_f["compensated_step_ids"]) >= 1
    assert any(e.type == "saga_compensated" for e in store.read(incident_stream(iid_fail)))
    assert client.get(f"/incidents/{iid_fail}").json()["incident"]["status"] == State.ESCALATED.value


def test_scenario_g_self_heal_backoff_sync_window_and_flux_interval(env) -> None:
    cfg, store, clock, rem, app_state, client, _ = env
    ce = ChangeEvent(
        id="CHG-GV",
        source="git",
        object_kind="DestinationRule",
        object_name="ledger-service",
        repository="infra/mesh",
        field="trafficPolicy.connectionPool.http.http1MaxPendingRequests",
        previous_value=1024,
        current_value=8,
        commit_sha="999beef",
        committed_at=BASE_NOW - timedelta(hours=3),
    )

    # 1. Scenario G demo_override: OOB roll_back gets self-heal reverted with backoff [2, 6, 18...]
    iid_g = "INC-GGGGGG"
    sc_g = {
        "demo_override": True,
        "controllers": [
            {
                "name": "argocd",
                "app": "infra-mesh",
                "path": "infra/mesh",
                "self_heal": True,
                "self_heal_backoff_seconds": [2, 6, 18],
            }
        ],
    }
    _seed_gitops_incident(
        store, incident_id=iid_g, run_id="RUN-GGGGGG22", change_events=[ce], scenario_context=sc_g
    )
    plan_g = client.post(
        f"/incidents/{iid_g}/plans", json={"actions": ["roll_back"], "rationale": "demo OOB"}
    ).json()
    rb = next(a for a in plan_g["actions"] if a["action"] == "roll_back")
    client.post(
        f"/incidents/{iid_g}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": plan_g["id"], "action_id": rb["id"], "decision": "approve", "rationale": "demo OOB"},
    )
    # Run OOB execution
    HANDLERS["execute_action"](
        {
            "incident_id": iid_g,
            "run_id": "RUN-GGGGGG22",
            "plan_id": plan_g["id"],
            "action": rb,
            "idempotency_key": "idem-g-oob-1",
            "scenario_context": sc_g,
        },
        app_state,
    )
    # Advance 2s -> Argo CD self-heal reverts it!
    clock.advance(seconds=3)
    ticks = tick_all_controllers(app_state)
    assert any(t["incident_id"] == iid_g and t["action"] == "self_heal_reverted" for t in ticks)
    assert any(e.type == "self_heal_reverted" for e in store.read(incident_stream(iid_g)))

    # 2. Variant: gitops-sync-window (deny window blocks sync until end, then sync_confirmed fires)
    iid_sw = "INC-SYNCWN"
    win_end = BASE_NOW + timedelta(minutes=5)
    sc_sw = {
        "controllers": [
            {
                "name": "argocd",
                "app": "infra-mesh",
                "path": "infra/mesh",
                "auto_sync": True,
                "self_heal": True,
            }
        ],
        "sync_windows": [
            {
                "controller": "argocd",
                "kind": "deny",
                "start": (BASE_NOW - timedelta(minutes=10)).isoformat(),
                "end": win_end.isoformat(),
            }
        ],
    }
    _seed_gitops_incident(
        store, incident_id=iid_sw, run_id="RUN-SYNCWN22", change_events=[ce], scenario_context=sc_sw
    )
    plan_sw = client.post(f"/incidents/{iid_sw}/plans", json={"rationale": "gitops-sync-window"}).json()
    act_sw = next(a for a in plan_sw["actions"] if a["action"] == "open_revert_pr")
    client.post(
        f"/incidents/{iid_sw}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": plan_sw["id"], "action_id": act_sw["id"], "decision": "approve", "rationale": "ok"},
    )
    client.post(
        f"/incidents/{iid_sw}/actions",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={
            "plan_id": plan_sw["id"],
            "action_id": act_sw["id"],
            "action": act_sw["action"],
            "target": act_sw["target"],
            "actor": "sre",
            "idempotency_key": "idem-sw-1",
        },
    )
    _drain_outbox(store, app_state)
    saga_sw = store.platform_state_get(f"saga:SAGA-{plan_sw['id']}-{act_sw['id']}")
    assert saga_sw["status"] == "waiting_sync"

    # Advance past deny window end -> controller tick confirms sync & completes saga!
    clock.advance(minutes=6)
    ticks_sw = tick_all_controllers(app_state)
    assert any(t["incident_id"] == iid_sw and t["action"] == "sync_confirmed" for t in ticks_sw)

    # 3. Variant: gitops-flux-slow (Flux Kustomization interval=10m holds waiting until 10m elapses)
    iid_fl = "INC-FLUXSL"
    sc_fl = {
        "controllers": [
            {"name": "flux", "kind": "Kustomization", "path": "infra/mesh", "interval": "10m", "prune": True}
        ]
    }
    _seed_gitops_incident(
        store, incident_id=iid_fl, run_id="RUN-FLUXSL22", change_events=[ce], scenario_context=sc_fl
    )
    plan_fl = client.post(f"/incidents/{iid_fl}/plans", json={"rationale": "flux slow"}).json()
    act_fl = next(a for a in plan_fl["actions"] if a["action"] == "open_revert_pr")
    # SyncWindowGuard reports Flux 10m interval expectation
    assert any(v["guard"] == "sync_window" and "10m" in v["reason"] for v in act_fl["guard_verdicts"])
    client.post(
        f"/incidents/{iid_fl}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": plan_fl["id"], "action_id": act_fl["id"], "decision": "approve", "rationale": "ok"},
    )
    client.post(
        f"/incidents/{iid_fl}/actions",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={
            "plan_id": plan_fl["id"],
            "action_id": act_fl["id"],
            "action": act_fl["action"],
            "target": act_fl["target"],
            "actor": "sre",
            "idempotency_key": "idem-fl-1",
        },
    )
    _drain_outbox(store, app_state)
    assert store.platform_state_get(f"saga:SAGA-{plan_fl['id']}-{act_fl['id']}")["status"] == "waiting_sync"

    # Advancing 5m -> still pending; advancing another 6m (11m total >= 10m interval) -> sync_confirmed!
    clock.advance(minutes=5)
    t_5m = tick_all_controllers(app_state)
    assert any(t["incident_id"] == iid_fl and t["action"] == "sync_pending" for t in t_5m)
    assert not any(t["incident_id"] == iid_fl and t["action"] == "sync_confirmed" for t in t_5m)
    clock.advance(minutes=6)
    ticks_fl = tick_all_controllers(app_state)
    assert any(t["incident_id"] == iid_fl and t["action"] == "sync_confirmed" for t in ticks_fl)


def test_scenario_m_metastable_hold_and_max_identical_plans_escalation(env) -> None:
    cfg, store, clock, _, app_state, client, _ = env
    iid = "INC-MMMMM2"
    _seed_gitops_incident(
        store,
        incident_id=iid,
        run_id="RUN-MMMMM222",
        mechanism="genuine_upstream_error",
        change_events=[],
    )

    # First plan: shed_load (L2)
    client.put(
        "/autonomy", headers={"X-DuiPata-Role": "sre-oncall"}, json={"level": "L2", "rationale": "scenario M"}
    )
    p1 = client.post(f"/incidents/{iid}/plans", json={"rationale": "metastable load shed #1"}).json()
    shed = next(a for a in p1["actions"] if a["action"] == "shed_load")

    # Approve & run shed_load -> holds in VERIFYING cleanly while elapsed < hold_minutes (5m)
    client.post(
        f"/incidents/{iid}/approvals",
        headers={"X-DuiPata-Role": "platform-engineer"},
        json={"plan_id": p1["id"], "action_id": shed["id"], "decision": "approve", "rationale": "shed 25%"},
    )
    client.post(
        f"/incidents/{iid}/actions",
        headers={"X-DuiPata-Role": "sre-oncall"},
        json={
            "plan_id": p1["id"],
            "action_id": shed["id"],
            "action": shed["action"],
            "target": shed["target"],
            "actor": "sre",
            "idempotency_key": "idem-m-1",
        },
    )
    _drain_outbox(store, app_state)  # executes shed_load & runs verify_after at t=0 (<5m hold!)

    # During hold (<5m): cause_removed=False, symptom_resolved=True -> still holding in VERIFYING!
    hold_res = evaluate_hold(
        events=list(store.read(incident_stream(iid))),
        plan=Plan.model_validate(p1),
        attribution=None,
        config=cfg,
        now=BASE_NOW + timedelta(minutes=2),
        symptom_resolved=True,
        cause_removed=False,
    )
    assert hold_res.still_holding is True
    assert hold_res.should_escalate is False

    # Propose 2nd identical plan (count=1 < max_identical_plans=2), then failure & 3rd attempt hits max_identical_plans -> ESCALATED!
    p2 = client.post(f"/incidents/{iid}/plans", json={"rationale": "metastable load shed #2"}).json()
    assert p2["id"] != p1["id"]
    # 3rd identical auto-plan sees count == 2 >= max_identical_plans -> escalates cleanly without loop!
    p3 = client.post(f"/incidents/{iid}/plans", json={"rationale": "would loop if allowed"}).json()
    assert p3["approval_state"] == "escalated"
    assert client.get(f"/incidents/{iid}").json()["incident"]["status"] == State.ESCALATED.value
    assert any(e.type == "incident_escalated" for e in store.read(incident_stream(iid)))

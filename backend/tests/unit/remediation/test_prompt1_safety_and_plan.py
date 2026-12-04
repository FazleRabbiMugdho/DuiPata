"""Track 3 Prompt 1 unit & API tests: safety chain, recovery ladder, approvals, autonomy, kill switch."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.store.sqlite_test import SqliteTestAuditStore
from api.main import create_app
from core.command import IncidentCommandHandler
from core.config import load_config
from core.events import incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import (
    Attribution,
    BlastRadius,
    ChangeEvent,
    FieldChange,
    GuardVerdict,
    PlanAction,
    SliResult,
)
from core.models.errors import (
    ApprovalRequired,
    InvalidTransition,
    RecentHumanChange,
    ValidationFailed,
)
from core.models.slo import BudgetStatus
from core.pipeline import Ports
from core.plan import build_plan
from core.safety import REGISTRY as GUARD_REGISTRY
from core.safety import SafetyChain, SafetyContext

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"
BASE_NOW = datetime(2026, 4, 20, 4, 30, 0, tzinfo=UTC)  # 10:30 BST


@pytest.fixture()
def env():
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    clock = FixtureClock(BASE_NOW)
    ports = Ports(audit_store=store, clock=clock)
    app_state = wiring.App(config=cfg, ports=ports, choices={})
    prev_app = wiring._app
    wiring._app = app_state
    handler = IncidentCommandHandler(ports, cfg)
    api = create_app()
    client = TestClient(api)
    try:
        yield cfg, store, clock, handler, client
    finally:
        wiring._app = prev_app


def _seed_attributed_incident(
    store: SqliteTestAuditStore,
    *,
    incident_id: str = "INC-TTTTT2",
    mechanism: str = "connection_pool_exhaustion",
    object_kind: str = "Service",
    object_name: str = "payments-api",
    change_event: ChangeEvent | None = None,
    scenario_context: dict | None = None,
    blast_services: list[str] | None = None,
    status: str = "ATTRIBUTED",
    intent: str = "accidental",
    now: datetime = BASE_NOW,
) -> None:
    stream = incident_stream(incident_id)
    run_id = f"RUN-{incident_id[4:]}AA"
    sli = SliResult(
        service="payments-api",
        good=4700,
        total=5000,
        sli=0.94,
        error_rate=0.06,
        single_window_burn=12.0,
        budget=BudgetStatus(total=259200.0, consumed=1200.0, remaining=258000.0, consumed_pct=0.46),
        config_snapshot_id="test",
    )
    attr = Attribution(
        object_kind=object_kind,
        object_name=object_name,
        fields=[FieldChange(field="db.pool.max_connections", previous_value=100, current_value=8)],
        mechanism=mechanism,
        intent=intent,
        change_event=change_event,
        evidence_ids=["EV-101"],
        support_text="evidence EV-101 confirms causal attribution",
    )
    svcs = blast_services or ["payments-api"]
    blast = BlastRadius(services=svcs, routes=["/v1/payments/charge"], user_visible_requests=300)

    ev_kwargs = dict(
        actor="rules", role="system", decision_source="rule_decided", config_snapshot_id="test", ts=now
    )
    tctx = TransitionContext(
        incident_id=incident_id,
        run_id=run_id,
        actor="rules",
        role="system",
        decision_source="rule_decided",
        config_snapshot_id="test",
        reason="seeded for track 3 test",
    )
    st1, tr1 = transition(State.DETECTED, Command.START_ATTRIBUTION, tctx)
    st2, tr2 = transition(st1, Command.ATTRIBUTE, tctx)
    assert st2.value == status
    events = [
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
                "change_events": [change_event.model_dump(mode="json")] if change_event else [],
            },
            **ev_kwargs,
        ),
        make_event(
            "indicator_computed",
            stream,
            {"run_id": run_id, "incident_id": incident_id, "sli": sli.model_dump(mode="json")},
            **ev_kwargs,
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
            **ev_kwargs,
        ),
        *tr2,
    ]
    store.append(stream, events, expected_seq=0)


def test_scenario_a_human_recency_and_ladder_order(env) -> None:
    cfg, store, clock, handler, _ = env
    change_ts = BASE_NOW - timedelta(minutes=10)
    ce = ChangeEvent(
        id="CHG-A",
        source="git",
        object_kind="Service",
        object_name="payments-api",
        repository="infra/mesh",
        author="dev-a",
        merged_by="reviewer-b",
        commit_sha="a1b2c3d4",
        message="tune db pool connections",
        committed_at=change_ts,
        merged_at=change_ts,
    )
    attr = Attribution(
        object_kind="Service",
        object_name="payments-api",
        fields=[FieldChange(field="db.pool.max_connections", previous_value=100, current_value=8)],
        mechanism="connection_pool_exhaustion",
        change_event=ce,
        evidence_ids=["EV-1"],
        support_text="db pool dropped from 100 to 8",
    )
    plan = build_plan(
        incident_id="INC-AAAAAA",
        config=cfg,
        attribution=attr,
        change_events=[ce],
        remediation_adapter="simulated",
    )
    names = [a.action for a in plan.actions]
    assert names[0] == "circuit_break_single_route"
    assert "open_revert_pr" in names
    assert names[-1] == "escalate"
    # Ladder levels strictly ascending (except last escalate which is level 9)
    non_esc = [a.ladder_level for a in plan.actions if a.action != "escalate"]
    assert non_esc == sorted(non_esc)

    chain = SafetyChain(cfg)
    revert_act = next(a for a in plan.actions if a.action == "open_revert_pr")
    res_plan = chain.evaluate_action(
        revert_act,
        SafetyContext(
            incident_id="INC-AAAAAA",
            config=cfg,
            now=BASE_NOW,
            effective_autonomy="L2",
            attribution=attr,
            change_events=[ce],
            is_auto_execute=False,
        ),
        audit_store=store,
    )
    assert res_plan.requires_approval is True
    hr_v = next(v for v in res_plan.verdicts if v.guard == "human_recency")
    assert hr_v.verdict == "REQUIRE_APPROVAL"
    assert hr_v.details["principal"] in ("dev-a", "reviewer-b")
    assert hr_v.details["age_minutes"] == 10
    assert hr_v.details["hold_minutes"] == cfg.slo.safety.human_change_hold_minutes

    # Auto-execute path refuses with RECENT_HUMAN_CHANGE
    res_auto = chain.evaluate_action(
        revert_act,
        SafetyContext(
            incident_id="INC-AAAAAA",
            config=cfg,
            now=BASE_NOW,
            effective_autonomy="L3",
            attribution=attr,
            change_events=[ce],
            is_auto_execute=True,
        ),
        audit_store=store,
    )
    assert res_auto.refused_by is not None
    assert res_auto.refused_by.guard == "human_recency"
    assert res_auto.refused_by.error_code == "RECENT_HUMAN_CHANGE"

    # Bot principals do not count as human changes
    bot_ce = ce.model_copy(update={"author": "dependabot[bot]", "merged_by": "github-actions[bot]"})
    res_bot = chain.evaluate_action(
        revert_act,
        SafetyContext(
            incident_id="INC-AAAAAA",
            config=cfg,
            now=BASE_NOW,
            effective_autonomy="L2",
            attribution=attr.model_copy(update={"change_event": bot_ce}),
            change_events=[bot_ce],
        ),
        audit_store=store,
    )
    bot_hr = next(v for v in res_bot.verdicts if v.guard == "human_recency")
    assert bot_hr.verdict == "PASS"


def test_scenario_f_emergency_and_deliberate_intent(env) -> None:
    cfg, store, _, _, _ = env
    change_ts = BASE_NOW - timedelta(minutes=22)
    ce = ChangeEvent(
        id="CHG-F",
        source="git",
        object_kind="Service",
        object_name="checkout-api",
        author="sre-lead",
        commit_sha="f00dbabe",
        message="EMERGENCY-412: disable canary retry cap during checkout incident",
        change_record="CHG-412",
        committed_at=change_ts,
    )
    attr = Attribution(
        object_kind="Service",
        object_name="checkout-api",
        fields=[FieldChange(field="retry_cap", previous_value=50, current_value=0)],
        mechanism="retry_amplification",
        intent="deliberate_mitigation",
        change_event=ce,
        evidence_ids=["EV-F1"],
        support_text="emergency commit toggled retry cap",
    )
    action = PlanAction(
        id="ACT-FFFFFF",
        action="open_revert_pr",
        target="Service/checkout-api",
        args={"commit_sha": "f00dbabe"},
        ladder_level=4,
        idempotency_class="idempotent",
        reversibility=True,
        blast_radius=1,
    )
    chain = SafetyChain(cfg)
    out = chain.evaluate_action(
        action,
        SafetyContext(
            incident_id="INC-FFFFFF",
            config=cfg,
            now=BASE_NOW,
            effective_autonomy="L2",
            attribution=attr,
            change_events=[ce],
        ),
        audit_store=store,
    )
    hr = next(v for v in out.verdicts if v.guard == "human_recency")
    em = next(v for v in out.verdicts if v.guard == "emergency")
    assert hr.verdict == "REQUIRE_APPROVAL"
    assert em.verdict == "REQUIRE_APPROVAL"
    assert em.details["change_record"] == "CHG-412"
    assert "intent=deliberate_mitigation" in em.details["signals"]

    # Guard evaluation order matches config/safety_chain.yaml verbatim
    assert [v.guard for v in out.verdicts] == list(cfg.safety_chain.chain)


def test_scenario_g_self_heal_ownership_conflict_and_sync_window_bypass(env) -> None:
    cfg, store, _, handler, client = env
    ce = ChangeEvent(
        id="CHG-G",
        source="git",
        object_kind="DestinationRule",
        object_name="payments-mesh",
        repository="infra/mesh",
        author="mesh-bot",
        commit_sha="deadbeef",
        message="update circuit breaker",
        committed_at=BASE_NOW - timedelta(hours=3),
    )
    sc_ctx = {
        "controllers": [
            {
                "name": "argocd",
                "app": "infra-mesh",
                "path": "infra/mesh",
                "self_heal": True,
                "revert_within_seconds": 30,
                "self_heal_backoff_seconds": [2, 6, 18, 54, 162, 300],
            }
        ],
        "sync_windows": [],
    }
    _seed_attributed_incident(
        store,
        incident_id="INC-GGGGGG",
        object_kind="DestinationRule",
        object_name="payments-mesh",
        change_event=ce,
        scenario_context=sc_ctx,
    )
    # Explicit out-of-band roll_back is REFUSEd with CONTROLLER_CONFLICT & offers open_revert_pr
    r = client.post(
        "/incidents/INC-GGGGGG/plans",
        json={"actions": ["roll_back"], "rationale": "operator tries direct kubectl patch"},
    )
    assert r.status_code == 200
    body = r.json()
    rb = next(a for a in body["actions"] if a["action"] == "roll_back")
    sh = next(v for v in rb["guard_verdicts"] if v["guard"] == "self_heal_ownership")
    assert sh["verdict"] == "REFUSE"
    assert sh["error_code"] == "CONTROLLER_CONFLICT"
    assert sh["details"]["offered_action"] == "open_revert_pr"
    # Short-circuit: guards after self_heal_ownership did not execute
    idx_sh = cfg.safety_chain.chain.index("self_heal_ownership")
    assert [v["guard"] for v in rb["guard_verdicts"]] == cfg.safety_chain.chain[: idx_sh + 1]

    # When an active deny window pauses argocd self-heal, out-of-band is not refused as conflict
    chain = SafetyChain(cfg)
    sw_ctx = {
        **sc_ctx,
        "sync_windows": [
            {
                "controller": "argocd",
                "kind": "deny",
                "active_at_end": True,
                "start": (BASE_NOW - timedelta(minutes=10)).isoformat(),
                "end": (BASE_NOW + timedelta(minutes=50)).isoformat(),
            }
        ],
    }
    res_win = chain.evaluate_action(
        PlanAction(
            id="ACT-GGGGGG",
            action="roll_back",
            target="DestinationRule/payments-mesh",
            args={"via": "out_of_band"},
            ladder_level=4,
            idempotency_class="idempotent",
            reversibility=True,
            blast_radius=1,
        ),
        SafetyContext(
            incident_id="INC-GGGGGG",
            config=cfg,
            now=BASE_NOW,
            effective_autonomy="L2",
            attribution=Attribution(
                object_kind="DestinationRule",
                object_name="payments-mesh",
                mechanism="connection_pool_exhaustion",
                change_event=ce,
                support_text="mesh DestinationRule modified by git",
            ),
            scenario_context=sw_ctx,
            is_explicit_oob=True,
        ),
        audit_store=store,
    )
    sh_win = next(v for v in res_win.verdicts if v.guard == "self_heal_ownership")
    assert sh_win.verdict == "PASS"
    assert sh_win.details["sync_window_paused"] is True


def test_three_distinguishable_409_errors_and_forbidden_first_step(env) -> None:
    cfg, store, _, handler, client = env
    change_ts = BASE_NOW - timedelta(minutes=5)
    ce = ChangeEvent(
        id="CHG-409",
        source="git",
        object_kind="Service",
        object_name="payments-api",
        author="alice",
        commit_sha="cafe1234",
        committed_at=change_ts,
    )
    _seed_attributed_incident(store, incident_id="INC-CCCCCC", change_event=ce)

    # forbidden_first_step triggers 422 VALIDATION_FAILED
    bad_plan = client.post(
        "/incidents/INC-CCCCCC/plans",
        json={"actions": ["restart_service", "open_revert_pr"], "rationale": "skip ladder"},
    )
    assert bad_plan.status_code == 422
    assert bad_plan.json()["error"] == "VALIDATION_FAILED"

    # Also test direct build_plan validation for scale_service
    with pytest.raises(ValidationFailed):
        build_plan(
            incident_id="INC-CCCCCC", config=cfg, attribution=None, requested_actions=["scale_service"]
        )

    # Create valid plan -> AWAITING_APPROVAL
    p = client.post("/incidents/INC-CCCCCC/plans", json={"rationale": "build ladder"}).json()
    plan_id = p["id"]

    # Check FastAPI exception handlers yield 3 distinct 409 codes with machine-readable bodies
    assert RecentHumanChange.status == 409 and RecentHumanChange.code == "RECENT_HUMAN_CHANGE"
    assert ApprovalRequired.status == 409 and ApprovalRequired.code == "APPROVAL_REQUIRED"
    assert InvalidTransition.status == 409 and InvalidTransition.code == "INVALID_TRANSITION"

    with pytest.raises(RecentHumanChange):
        handler._raise_guard_refusal(
            GuardVerdict(
                guard="human_recency",
                verdict="REFUSE",
                reason="changed 5m ago",
                error_code="RECENT_HUMAN_CHANGE",
            ),
            "AWAITING_APPROVAL",
        )
    with pytest.raises(ApprovalRequired):
        handler._raise_guard_refusal(
            GuardVerdict(
                guard="approval", verdict="REFUSE", reason="need approval", error_code="APPROVAL_REQUIRED"
            ),
            "AWAITING_APPROVAL",
        )

    # Reject plan -> NEEDS_REVIEW, then another approve call yields HTTP 409 INVALID_TRANSITION
    rej = client.post(
        "/incidents/INC-CCCCCC/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "ops-lead"},
        json={"plan_id": plan_id, "decision": "reject", "rationale": "unsafe parameter"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == State.NEEDS_REVIEW.value

    bad_tr = client.post(
        "/incidents/INC-CCCCCC/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "ops-lead"},
        json={"plan_id": plan_id, "decision": "approve", "rationale": "too late"},
    )
    assert bad_tr.status_code == 409
    assert bad_tr.json()["error"] == "INVALID_TRANSITION"
    assert bad_tr.json()["detail"]["current_status"] == State.NEEDS_REVIEW.value


def test_dynamic_guard_extensibility(env) -> None:
    cfg, store, _, _, _ = env

    class FreezeWindowGuard:
        id = "maintenance_freeze"

        def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
            return GuardVerdict(
                guard=self.id,
                verdict="REFUSE",
                reason="scheduled freeze window active",
                error_code="INVALID_TRANSITION",
                details={"window": "freeze-01"},
            )

    new_sc = cfg.safety_chain.model_copy(
        update={"chain": ["human_recency", "maintenance_freeze", "approval"]}
    )
    new_cfg = replace(cfg, safety_chain=new_sc)
    reg = {**GUARD_REGISTRY, "maintenance_freeze": FreezeWindowGuard}
    chain = SafetyChain(new_cfg, registry=reg)
    action = PlanAction(
        id="ACT-EEEEEE",
        action="circuit_break_single_route",
        target="/v1/payments/charge",
        ladder_level=3,
        idempotency_class="idempotent",
        reversibility=True,
        blast_radius=1,
    )
    out = chain.evaluate_action(
        action,
        SafetyContext(incident_id="INC-EEEEEE", config=new_cfg, now=BASE_NOW, effective_autonomy="L3"),
        audit_store=store,
    )
    assert [v.guard for v in out.verdicts] == ["human_recency", "maintenance_freeze"]
    assert out.refused_by is not None
    assert out.refused_by.guard == "maintenance_freeze"


def test_kill_switch_autonomy_edit_and_patch_flow(env) -> None:
    cfg, store, _, handler, client = env
    _seed_attributed_incident(store, incident_id="INC-OPSSSS")

    # Role gating on PUT /autonomy and POST /kill-switch
    denied = client.put("/autonomy", headers={"X-DuiPata-Role": "service-owner"}, json={"level": "L3"})
    assert denied.status_code == 403

    ok_auto = client.put(
        "/autonomy",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"level": "L2", "rationale": "allow L2 during game day"},
    )
    assert ok_auto.status_code == 200
    assert ok_auto.json()["default"] == "L2"

    # PATCH /incidents/{id} writes severity_changed + correction_recorded
    patched = client.patch(
        "/incidents/INC-OPSSSS",
        headers={"X-DuiPata-Role": "eng-manager", "X-DuiPata-Actor": "mgr-1"},
        json={"severity": "SEV-2", "reason": "canary traffic only"},
    )
    assert patched.status_code == 200
    assert patched.json()["severity"] == "SEV-2"
    corrs = list((store.platform_state_get("corrections") or {}).values())
    assert any(c["kind"] == "severity_change" and c["after"]["severity"] == "SEV-2" for c in corrs)

    # Create plan & approve WITH edited_args -> plan_edited + correction_recorded + approval_granted
    plan = client.post("/incidents/INC-OPSSSS/plans", json={"rationale": "build ladder"}).json()
    target_act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")

    # Turn Kill Switch ON -> blocks approval with 409 KILL_SWITCH_ACTIVE, drops effective level to L0
    ks_on = client.post(
        "/kill-switch",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"on": True, "rationale": "emergency freeze"},
    )
    assert ks_on.status_code == 200
    assert ks_on.json()["effective_level"] == "L0"

    blocked_appr = client.post(
        "/incidents/INC-OPSSSS/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "plat-1"},
        json={
            "plan_id": plan["id"],
            "action_id": target_act["id"],
            "decision": "approve",
            "edited_args": {"pool_size": 128},
            "rationale": "bump pool while freeze is off",
        },
    )
    assert blocked_appr.status_code == 409
    assert blocked_appr.json()["error"] == "KILL_SWITCH_ACTIVE"

    # Turn Kill Switch OFF -> approve with edited_args succeeds & persists edit + correction
    ks_off = client.post(
        "/kill-switch",
        headers={"X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-1"},
        json={"on": False, "rationale": "freeze lifted"},
    )
    assert ks_off.status_code == 200
    assert ks_off.json()["effective_level"] == "L2"

    appr = client.post(
        "/incidents/INC-OPSSSS/approvals",
        headers={"X-DuiPata-Role": "platform-engineer", "X-DuiPata-Actor": "plat-1"},
        json={
            "plan_id": plan["id"],
            "action_id": target_act["id"],
            "decision": "approve",
            "edited_args": {"pool_size": 128},
            "rationale": "increase pool safely",
        },
    )
    assert appr.status_code == 200
    adata = appr.json()
    assert adata["approval_state"] == "approved"
    assert adata["status"] == State.EXECUTING.value
    assert adata["edited_from"] == plan["id"]
    edited_act = next(a for a in adata["plan"]["actions"] if a["id"] == target_act["id"])
    assert edited_act["args"]["pool_size"] == 128

    stream_types = [e.type for e in store.read(incident_stream("INC-OPSSSS"))]
    assert "plan_edited" in stream_types
    assert "correction_recorded" in stream_types
    assert "approval_granted" in stream_types
    all_corrs = list((store.platform_state_get("corrections") or {}).values())
    assert any(c["kind"] == "plan_edit" and c["after"].get("pool_size") == 128 for c in all_corrs)

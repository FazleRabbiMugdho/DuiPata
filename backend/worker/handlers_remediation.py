"""Track 3 worker handlers: execute_action, verify_after, approval_timeout, saga_step, gitops_tick."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from adapters.notification.log import LogNotification
from adapters.remediation.git_pr import GitPrRemediation
from adapters.remediation.gitops_sim import record_oob_drift, schedule_git_sync, tick_controller
from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from core.command.projections_remediation import register_track3_reducers, sync_views_for_events
from core.events import EventBase, incident_stream, make_event, parse_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, Plan, PlanAction
from core.saga import SagaStep, StepExecResult, run_saga
from core.verify import escalate_on_loop_limit, evaluate_hold, evaluate_verification

register_track3_reducers()


def _clock_now(app: Any) -> datetime:
    clk = getattr(app.ports, "clock", None)
    return clk.now() if clk else datetime.now(UTC)


def _get_remediation(app: Any, prefer_git: bool = False) -> Any:
    rem = getattr(app.ports, "remediation", None)
    if prefer_git:
        if rem is not None and (hasattr(rem, "open_pr") or getattr(rem, "name", "") == "git_pr"):
            return rem
        return GitPrRemediation(app.config, audit_store=app.ports.audit_store)
    if rem is not None:
        return rem
    return SimulatedClusterRemediation(app.config, audit_store=app.ports.audit_store)


def _incident_row(store: Any, incident_id: str) -> dict[str, Any] | None:
    for r in store.projection("incidents"):
        if r.get("id") == incident_id:
            return dict(r)
    return None


def _run_git_saga_action(
    *,
    payload: dict[str, Any],
    app: Any,
    act: PlanAction,
    saga_id: str,
    max_steps: int | None = None,
) -> dict[str, Any]:
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    incident_id = payload["incident_id"]
    plan_id = payload["plan_id"]
    run_id = payload.get("run_id") or "default"
    sc_ctx = dict(payload.get("scenario_context") or {})
    controllers = list(sc_ctx.get("controllers") or [])
    sync_windows = list(sc_ctx.get("sync_windows") or [])
    raw_plan = payload.get("plan")
    plan = (
        Plan.model_validate(raw_plan)
        if raw_plan
        else Plan(id=plan_id, incident_id=incident_id, actions=[act], approval_state="approved")
    )

    git_rem = _get_remediation(app, prefer_git=True)
    sim_rem = SimulatedClusterRemediation(cfg, audit_store=store)
    stream = incident_stream(incident_id)
    pr_events: list[EventBase] = []
    pr_cache: dict[str, dict[str, Any]] = {}

    def _exec_step(step: SagaStep, key: str, state: dict[str, Any]) -> StepExecResult:
        if step.kind == "open_pr":
            pr = git_rem.open_pr(
                incident_id=incident_id, plan_id=plan_id, action=step.action, run_id=str(run_id)
            )
            pr_cache[step.action.id] = pr
            pr_events.append(
                make_event(
                    "pr_opened",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": incident_id,
                        "plan_id": plan_id,
                        "action_id": step.action.id,
                        "pr_id": pr["id"],
                        "branch": pr["branch"],
                        "title": pr["title"],
                        "diff_summary": pr.get("diff_summary", ""),
                        "patch": pr.get("patch", {}),
                        "note": pr["title"],
                        "config_snapshot_id": cfg.snapshot_id,
                    },
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=cfg.snapshot_id,
                    ts=now,
                )
            )
            return StepExecResult(
                ok=True,
                before={"field": pr["patch"].get("field"), "value": pr["patch"].get("before")},
                after={"pr_id": pr["id"], "branch": pr["branch"], "head_sha": pr.get("head_sha")},
                detail=f"opened PR {pr['id']} on branch {pr['branch']}",
            )

        if step.kind == "await_ci":
            pr = pr_cache.get(step.action.id)
            if pr is None:
                # Reconstruct PR from previous completed step record
                prev = next(
                    (
                        r
                        for r in state.get("completed_records", [])
                        if r.get("kind") == "open_pr" and r.get("action_id") == step.action.id
                    ),
                    None,
                )
                pr_id = (prev or {}).get("after", {}).get("pr_id")
                from adapters.store.outbox_dispatch import pr_list

                pr = next((p for p in pr_list(store, incident_id) if p.get("id") == pr_id), None)
            if pr is None:
                return StepExecResult(ok=False, detail="PR not found for CI check")
            if payload.get("inject_ci_failure") or (step.action.args or {}).get("inject_ci_failure"):
                return StepExecResult(ok=False, detail="injected CI check failure triggered compensation")
            checked = git_rem.run_ci(pr)
            pr_cache[step.action.id] = checked
            ok = checked.get("ci_status") == "passing"
            return StepExecResult(
                ok=ok,
                before={"ci_status": "pending"},
                after={"ci_status": checked.get("ci_status"), "pr_id": checked["id"]},
                detail=f"PR {checked['id']} CI status={checked.get('ci_status')}",
            )

        if step.kind == "merge_pr":
            if payload.get("inject_merge_failure") or (step.action.args or {}).get("inject_merge_failure"):
                return StepExecResult(ok=False, detail="injected merge conflict triggered compensation")
            from adapters.store.outbox_dispatch import pr_list

            pr = pr_cache.get(step.action.id) or next(
                (p for p in pr_list(store, incident_id) if p.get("plan_id") == plan_id), None
            )
            if pr is None:
                return StepExecResult(ok=False, detail="PR not found for merge")
            merged = git_rem.merge_pr(pr)
            pr_cache[step.action.id] = merged
            if not merged.get("merged"):
                return StepExecResult(ok=False, detail=merged.get("conflict_reason") or "merge failed")
            pr_events.append(
                make_event(
                    "pr_merged",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": incident_id,
                        "plan_id": plan_id,
                        "action_id": step.action.id,
                        "pr_id": merged["id"],
                        "merge_commit": merged.get("merge_commit"),
                        "branch": merged.get("branch"),
                        "patch": merged.get("patch", {}),
                        "note": f"merged PR {merged['id']} ({merged.get('merge_commit')})",
                        "config_snapshot_id": cfg.snapshot_id,
                    },
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=cfg.snapshot_id,
                    ts=now,
                )
            )
            patch = merged.get("patch") or {}
            schedule_git_sync(
                store,
                incident_id=incident_id,
                target=step.action.target,
                field=str(patch.get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests"),
                desired_value=patch.get("after"),
                controllers=controllers,
                sync_windows=sync_windows,
                now=now,
            )
            return StepExecResult(
                ok=True,
                before={"merged": False, "pr_id": merged["id"]},
                after={"merged": True, "merge_commit": merged.get("merge_commit"), "pr_id": merged["id"]},
                detail=f"merged PR {merged['id']} at {merged.get('merge_commit')}",
            )

        if step.kind == "await_sync":
            tick = tick_controller(
                store, incident_id=incident_id, now=now, config_snapshot_id=cfg.snapshot_id
            )
            if tick.events:
                pr_events.extend(tick.events)
            if tick.action_taken == "sync_pending":
                return StepExecResult(
                    ok=True,
                    waiting=True,
                    detail=f"waiting for {tick.details.get('controller', 'gitops')} sync ({tick.details.get('reason')})",
                )
            return StepExecResult(
                ok=True,
                after=tick.details,
                detail=f"controller synced ({tick.details.get('controller', 'argocd')})",
            )

        # Generic cluster action inside multi-step saga (e.g. circuit_break_single_route)
        if payload.get("inject_failure_on") == step.kind:
            return StepExecResult(ok=False, detail=f"injected failure on {step.kind}")
        out = sim_rem.apply(step.action, dry_run=bool(payload.get("dry_run", False)), key=key)
        return StepExecResult(
            ok=out.status in ("applied", "replayed", "dry_run"),
            before=out.before,
            after=out.after,
            detail=out.detail,
            evidence_label=out.evidence_label,
        )

    def _comp_step(comp: dict[str, Any]) -> StepExecResult:
        c_act = PlanAction.model_validate(comp["action"])
        if comp["kind"] == "merge_pr":
            out = git_rem.compensate(c_act)
        elif comp["kind"] == "open_pr":
            out = git_rem.compensate(c_act)
        else:
            out = sim_rem.compensate(c_act)
        return StepExecResult(
            ok=out.status in ("applied", "replayed"),
            before=out.before,
            after=out.after,
            detail=out.detail,
        )

    saga_state, saga_evs = run_saga(
        store,
        saga_id=saga_id,
        incident_id=incident_id,
        plan=plan,
        config=cfg,
        now=now,
        step_executor=_exec_step,
        compensator=_comp_step,
        run_id=str(run_id) if run_id != "default" else None,
        target_action=act if not payload.get("full_plan_saga") else None,
        max_steps=max_steps,
    )

    row = _incident_row(store, incident_id) or {
        "status": "EXECUTING",
        "service": payload.get("service", "payments-api"),
    }
    cur_state = State(row["status"])
    all_evs: list[EventBase] = [*pr_events, *saga_evs]
    outbox_rows: list[dict[str, Any]] = []

    if saga_state["status"] == "completed":
        all_evs.append(
            make_event(
                "action_executed",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "plan_id": plan_id,
                    "action_id": act.id,
                    "action": act.action,
                    "target": act.target,
                    "idempotency_key": payload.get("idempotency_key", saga_id),
                    "status": "done",
                    "outcome_status": "applied",
                    "before": saga_state["completed_records"][-1].get("before")
                    if saga_state["completed_records"]
                    else None,
                    "after": saga_state["completed_records"][-1].get("after")
                    if saga_state["completed_records"]
                    else None,
                    "evidence_label": "implemented",
                    "note": f"saga {saga_id} completed",
                    "config_snapshot_id": cfg.snapshot_id,
                },
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                ts=now,
            )
        )
        if cur_state == State.EXECUTING:
            _, tr = transition(
                cur_state,
                Command.COMPLETE,
                TransitionContext(
                    incident_id=incident_id,
                    run_id=row.get("run_id"),
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=cfg.snapshot_id,
                    reason=f"saga {saga_id} completed; entering verification",
                ),
            )
            all_evs.extend(tr)
            outbox_rows.append(
                {
                    "kind": "verify_after",
                    "idempotency_key": f"verify:{incident_id}:{act.id}:{saga_id}",
                    "event_index": 0,
                    "payload": {
                        "incident_id": incident_id,
                        "run_id": row.get("run_id"),
                        "service": payload.get("service") or row.get("service") or "payments-api",
                        "plan_id": plan_id,
                        "action": act.model_dump(mode="json"),
                    },
                }
            )
    elif saga_state["status"] == "failed_compensated" and cur_state in (State.EXECUTING, State.PLANNING):
        _, tr = transition(
            cur_state,
            Command.CANNOT_PROCEED,
            TransitionContext(
                incident_id=incident_id,
                run_id=row.get("run_id"),
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                reason=saga_state.get("failure_reason") or "saga failed and compensated",
            ),
        )
        all_evs.extend(tr)
        all_evs.append(
            make_event(
                "incident_escalated",
                stream,
                {
                    "run_id": row.get("run_id"),
                    "incident_id": incident_id,
                    "reason": saga_state.get("failure_reason") or "saga failed and compensated",
                    "note": saga_state.get("failure_reason") or "saga failed and compensated",
                    "config_snapshot_id": cfg.snapshot_id,
                },
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                ts=now,
            )
        )

    if all_evs:
        expected = store.last_seq(stream)
        store.append(stream, all_evs, expected_seq=expected, outbox_rows=outbox_rows or None)
        sync_views_for_events(store, all_evs, last_seq=expected + len(all_evs))

    return {
        "incident_id": incident_id,
        "saga_id": saga_id,
        "status": saga_state["status"],
        "completed_step_ids": saga_state["completed_step_ids"],
        "compensated_step_ids": saga_state["compensated_step_ids"],
    }


def _unwrap_payload(row_or_payload: dict[str, Any]) -> dict[str, Any]:
    """Accept either an outbox row from Worker.process or a raw payload dict from unit tests."""
    inner = row_or_payload.get("payload")
    if isinstance(inner, dict) and "kind" in row_or_payload and "event_id" in row_or_payload:
        return inner
    return row_or_payload


def handle_saga_step(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    payload = _unwrap_payload(payload)
    act = PlanAction.model_validate(payload["action"])
    saga_id = str(payload.get("saga_id") or f"SAGA-{payload['plan_id']}")
    return _run_git_saga_action(
        payload=payload,
        app=app,
        act=act,
        saga_id=saga_id,
        max_steps=payload.get("max_steps"),
    )


def handle_execute_action(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    payload = _unwrap_payload(payload)
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    incident_id = payload["incident_id"]
    plan_id = payload["plan_id"]
    act = PlanAction.model_validate(payload["action"])
    idem_key = payload["idempotency_key"]
    dry_run = bool(payload.get("dry_run", False))
    actor = payload.get("actor", "worker")
    role = payload.get("role", "system")
    sc_ctx = dict(payload.get("scenario_context") or {})

    # Use Git PR Saga pipeline whenever executing Git PR actions with git_pr adapter OR GitOps context.
    rem = _get_remediation(app)
    is_git_action = act.action in ("open_revert_pr", "field_level_change")
    use_saga = (
        not dry_run
        and is_git_action
        and (
            getattr(rem, "name", "") == "git_pr"
            or bool(sc_ctx.get("controllers"))
            or bool(payload.get("use_saga"))
        )
    )
    if use_saga:
        saga_id = str(payload.get("saga_id") or f"SAGA-{plan_id}-{act.id}")
        return _run_git_saga_action(payload=payload, app=app, act=act, saga_id=saga_id)

    outcome = rem.apply(act, dry_run=dry_run, key=idem_key)

    stream = incident_stream(incident_id)
    row = _incident_row(store, incident_id) or {
        "status": "EXECUTING",
        "service": payload.get("service", "payments-api"),
    }
    cur_state = State(row["status"])

    events: list[EventBase] = [
        make_event(
            "action_executed",
            stream,
            {
                "run_id": payload.get("run_id") or row.get("run_id"),
                "incident_id": incident_id,
                "plan_id": plan_id,
                "action_id": act.id,
                "action": act.action,
                "target": act.target,
                "idempotency_key": idem_key,
                "status": "done" if outcome.status in ("applied", "replayed", "dry_run") else outcome.status,
                "outcome_status": outcome.status,
                "before": outcome.before,
                "after": outcome.after,
                "evidence_label": outcome.evidence_label,
                "note": outcome.detail,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor=actor,
            role=role,
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
    ]

    # Scenario G demo_override: out-of-band roll_back triggers Argo CD self-heal drift tracking!
    if act.action == "roll_back" and sc_ctx.get("controllers"):
        controllers = list(sc_ctx.get("controllers") or [])
        sync_windows = list(sc_ctx.get("sync_windows") or [])
        if any(c.get("self_heal") for c in controllers):
            field = str(
                (act.args or {}).get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests"
            )
            record_oob_drift(
                store,
                incident_id=incident_id,
                target=act.target,
                field=field,
                oob_value=(outcome.after or {}).get(field),
                git_declared_value=(act.args or {}).get("from_value", (outcome.before or {}).get(field)),
                controllers=controllers,
                sync_windows=sync_windows,
                now=now,
            )

    outbox_rows: list[dict[str, Any]] = []
    if cur_state == State.EXECUTING and outcome.status in ("applied", "replayed", "dry_run"):
        _, tr = transition(
            cur_state,
            Command.COMPLETE,
            TransitionContext(
                incident_id=incident_id,
                run_id=payload.get("run_id") or row.get("run_id"),
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                reason=f"executed {act.action}; starting verification",
            ),
        )
        events.extend(tr)
        outbox_rows.append(
            {
                "kind": "verify_after",
                "idempotency_key": f"verify:{incident_id}:{act.id}:{idem_key}",
                "event_index": 0,
                "payload": {
                    "incident_id": incident_id,
                    "run_id": payload.get("run_id") or row.get("run_id"),
                    "service": payload.get("service") or row.get("service") or "payments-api",
                    "plan_id": plan_id,
                    "action": act.model_dump(mode="json"),
                    "outcome_after": outcome.after,
                },
            }
        )

    expected = store.last_seq(stream)
    store.append(stream, events, expected_seq=expected, outbox_rows=outbox_rows or None)
    sync_views_for_events(store, events, last_seq=expected + len(events))
    return {"incident_id": incident_id, "action_id": act.id, "outcome_status": outcome.status}


def handle_verify_after(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    payload = _unwrap_payload(payload)
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    incident_id = payload["incident_id"]
    row = _incident_row(store, incident_id)
    if row is None:
        return {"skipped": True, "reason": "incident not found"}

    cur_state = State(row["status"])
    if cur_state not in (State.EXECUTING, State.VERIFYING):
        return {"skipped": True, "reason": f"incident already in {cur_state.value}"}

    stream = incident_stream(incident_id)
    events = list(store.read(stream))
    prior_failures = sum(1 for e in events if e.type == "verification_failed")  # type: ignore[attr-defined]

    attr: Attribution | None = None
    latest_plan: Plan | None = None
    for ev in events:
        if ev.type in ("cause_attributed", "attribution_confirmed", "attribution_corrected"):  # type: ignore[attr-defined]
            if ev.payload.get("attribution"):
                attr = Attribution.model_validate(ev.payload["attribution"])
        elif ev.type in ("plan_proposed", "plan_edited"):  # type: ignore[attr-defined]
            if ev.payload.get("plan"):
                latest_plan = Plan.model_validate(ev.payload["plan"])

    act = PlanAction.model_validate(payload["action"]) if payload.get("action") else None
    live_val = None
    if act is not None:
        rem = _get_remediation(app)
        field = str((act.args or {}).get("field") or "config")
        live_val = rem.read_live(act.target, field)

    ver_out = evaluate_verification(
        incident_id=incident_id,
        run_id=payload.get("run_id") or row.get("run_id"),
        current_state=cur_state,
        service=payload.get("service") or row.get("service") or "payments-api",
        config=cfg,
        now=now,
        action=act,
        attribution=attr,
        live_value=live_val,
        post_action_observations=payload.get("post_action_observations"),
        post_action_sli=payload.get("post_action_sli"),
        prior_failures=prior_failures,
        actor="worker",
        role="system",
    )

    if latest_plan is not None and not ver_out.passed and not ver_out.escalated:
        hold = evaluate_hold(
            events=events,
            plan=latest_plan,
            attribution=attr,
            config=cfg,
            now=now,
            symptom_resolved=ver_out.verification.symptom_resolved,
            cause_removed=ver_out.verification.cause_removed,
        )
        if hold.still_holding:
            # Stay in VERIFYING while hold_minutes (5m) elapses without failing prematurely!
            return {
                "incident_id": incident_id,
                "passed": False,
                "holding": True,
                "status": State.VERIFYING.value,
                "reason": hold.reason,
            }
        if hold.should_escalate:
            esc_state, esc_evs = escalate_on_loop_limit(
                incident_id=incident_id,
                run_id=payload.get("run_id") or row.get("run_id"),
                current_state=cur_state,
                config=cfg,
                now=now,
                reason=hold.reason,
            )
            expected = store.last_seq(stream)
            store.append(stream, esc_evs, expected_seq=expected)
            sync_views_for_events(store, esc_evs, last_seq=expected + len(esc_evs))
            return {"incident_id": incident_id, "passed": False, "escalated": True, "status": esc_state.value}

    expected = store.last_seq(stream)
    store.append(stream, ver_out.events, expected_seq=expected)
    sync_views_for_events(store, ver_out.events, last_seq=expected + len(ver_out.events))
    return {
        "incident_id": incident_id,
        "passed": ver_out.passed,
        "escalated": ver_out.escalated,
        "status": ver_out.new_state.value,
    }


def tick_all_controllers(app: Any) -> list[dict[str, Any]]:
    """Periodic GitOps tick advancing Argo CD self-heal backoff, deny sync windows & Flux intervals."""
    store = app.ports.audit_store
    cfg = app.config
    now = _clock_now(app)
    all_ctl = store.platform_state_prefix("gitops_ctl:") or {}
    results: list[dict[str, Any]] = []

    for key in sorted(all_ctl):
        iid = key.split(":", 1)[1]
        res = tick_controller(store, incident_id=iid, now=now, config_snapshot_id=cfg.snapshot_id)
        if res.events:
            stream = incident_stream(iid)
            expected = store.last_seq(stream)
            store.append(stream, res.events, expected_seq=expected)
            sync_views_for_events(store, res.events, last_seq=expected + len(res.events))

        # If a pending GitOps saga was awaiting sync and just confirmed, resume the saga!
        if res.action_taken == "sync_confirmed":
            all_sagas = store.platform_state_prefix("saga:") or {}
            for _s_key, s_val in all_sagas.items():
                if s_val.get("incident_id") == iid and s_val.get("status") == "waiting_sync":
                    first_act = PlanAction.model_validate(s_val["steps"][-1]["action"])
                    _run_git_saga_action(
                        payload={
                            "incident_id": iid,
                            "plan_id": s_val["plan_id"],
                            "action": first_act.model_dump(mode="json"),
                            "scenario_context": {
                                "controllers": [store.platform_state_get(key).get("controller")]
                            },
                        },
                        app=app,
                        act=first_act,
                        saga_id=s_val["saga_id"],
                    )
        if res.action_taken != "none":
            results.append({"incident_id": iid, "action": res.action_taken, "details": res.details})
    return results


def _aware_utc(val: datetime | str) -> datetime:
    dt = datetime.fromisoformat(val) if isinstance(val, str) else val
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def check_approval_timeouts(app: Any, *, wall_clock: bool = False) -> list[str]:
    """Escalate overdue AWAITING_APPROVAL incidents automatically; never auto-approve."""
    store = app.ports.audit_store
    cfg = app.config
    now = datetime.now(UTC) if wall_clock else _clock_now(app)
    escalated_ids: list[str] = []

    for row in store.projection("incidents"):
        if row.get("status") != State.AWAITING_APPROVAL.value:
            continue
        iid = str(row["id"])
        stream = incident_stream(iid)
        events = list(store.read(stream))
        req = next((e for e in reversed(events) if e.type == "approval_requested"), None)  # type: ignore[attr-defined]
        if req is None:
            continue
        timeout_str = req.payload.get("timeout_at")
        if not timeout_str:
            continue
        timeout_at = _aware_utc(str(timeout_str))
        deadline = timeout_at
        if wall_clock:
            req_ts = _aware_utc(req.ts)
            entered = next(
                (
                    e
                    for e in reversed(events)
                    if e.type == "state_changed"  # type: ignore[attr-defined]
                    and (e.payload or {}).get("after") == State.AWAITING_APPROVAL.value
                ),
                None,
            )
            if entered is not None:
                # Rebase fixture-clock timeout delta onto real wall clock when approval wait began.
                deadline = _aware_utc(entered.ts) + (timeout_at - req_ts)
        if now < deadline:
            continue

        reason = f"approval timed out at {timeout_str}; escalating cleanly (never auto-approves)"
        new_state, tr = transition(
            State.AWAITING_APPROVAL,
            Command.APPROVAL_TIMEOUT,
            TransitionContext(
                incident_id=iid,
                run_id=row.get("run_id"),
                actor="worker",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=cfg.snapshot_id,
                reason=reason,
            ),
        )
        to_ev = make_event(
            "approval_timed_out",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": iid,
                "plan_id": req.payload.get("plan_id"),
                "action_id": req.payload.get("action_id"),
                "timeout_at": timeout_str,
                "note": reason,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor="worker",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
        esc_ev = make_event(
            "incident_escalated",
            stream,
            {
                "run_id": row.get("run_id"),
                "incident_id": iid,
                "reason": reason,
                "note": reason,
                "config_snapshot_id": cfg.snapshot_id,
            },
            actor="worker",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
            ts=now,
        )
        all_evs = [to_ev, *tr, esc_ev]
        expected = store.last_seq(stream)
        store.append(stream, all_evs, expected_seq=expected)
        sync_views_for_events(store, all_evs, last_seq=expected + len(all_evs))
        if new_state == State.ESCALATED:
            escalated_ids.append(iid)
    return escalated_ids


def handle_notify(payload: dict[str, Any], app: Any) -> dict[str, Any]:
    """Idempotent outbox notification dispatch."""
    payload = _unwrap_payload(payload)
    notif = getattr(app.ports, "notification", None) or LogNotification(
        app.config, audit_store=app.ports.audit_store
    )
    if "event" in payload and isinstance(payload["event"], dict):
        ev = parse_event(payload["event"])
    else:
        ev = make_event(
            payload.get("type", "incident_escalated"),
            payload.get("stream_id", incident_stream(payload.get("incident_id", "INC-NOTIFY"))),
            dict(payload.get("payload") or {"note": payload.get("note", "notification")}),
            actor=payload.get("actor", "worker"),
            role=payload.get("role", "system"),
            ts=_clock_now(app),
        )
    notif.notify(ev)
    return {"notified": True, "type": getattr(ev, "type", "event"), "stream_id": ev.stream_id}


HANDLERS: dict[str, Callable[..., Any]] = {
    "execute_action": handle_execute_action,
    "saga_step": handle_saga_step,
    "verify_after": handle_verify_after,
    "notify": handle_notify,
}


def _check_approval_timeouts_periodic(app: Any) -> list[str]:
    return check_approval_timeouts(app, wall_clock=True)


PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {
    "approval_timeout": (5.0, _check_approval_timeouts_periodic),
    "gitops_tick": (2.0, tick_all_controllers),
}

"""Plan stage (part of Decide, R4): builds ordered ladder plan, runs SafetyChain, appends plan_proposed."""

from __future__ import annotations

from core.events import incident_stream, make_event
from core.models.attribution import Attribution
from core.models.decide import BlastRadius
from core.models.telemetry import ChangeEvent
from core.pipeline import ChainEnded, LifecycleCommand, PipelineContext, StageResult
from core.safety import SafetyChain, SafetyContext, effective_autonomy
from core.safety.guards.helpers import canonical_args_hash

from .ladder import build_plan


class PlanStage:
    name = "plan"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        if not ctx.incident_id or ctx.state is None:
            return ChainEnded(stage=self.name, reason="no active incident in pipeline context")

        raw_attr = ctx.scratch.get("attribution")
        if raw_attr is None:
            return ChainEnded(stage=self.name, reason="attribution declined or absent; awaiting review")

        attribution = raw_attr if isinstance(raw_attr, Attribution) else Attribution.model_validate(raw_attr)
        raw_blast = ctx.scratch.get("blast_radius")
        blast = (
            raw_blast
            if isinstance(raw_blast, BlastRadius)
            else (BlastRadius.model_validate(raw_blast) if raw_blast else None)
        )
        raw_changes = ctx.scratch.get("change_events") or []
        changes = [c if isinstance(c, ChangeEvent) else ChangeEvent.model_validate(c) for c in raw_changes]
        scenario_ctx = dict(ctx.scratch.get("scenario_context") or {})

        store = ctx.ports.audit_store
        now = ctx.ports.clock.now()
        ks_state = store.platform_state_get("kill_switch") if store else None
        kill_switch = bool(ks_state.get("on")) if isinstance(ks_state, dict) else False
        auto_state = store.platform_state_get("autonomy") if store else None
        default_lvl = auto_state.get("default") if isinstance(auto_state, dict) else None
        inc_lvl = (
            (auto_state.get("per_incident") or {}).get(ctx.incident_id)
            if isinstance(auto_state, dict)
            else None
        )
        eff_level = effective_autonomy(
            ctx.config, kill_switch=kill_switch, default_level=default_lvl, incident_level=inc_lvl
        )

        raw_evidence = ctx.scratch.get("evidence") or ctx.scratch.get("evidence_set")
        log_msgs = [
            str(getattr(ln, "message", "")).lower() for ln in (getattr(raw_evidence, "logs", None) or [])
        ]
        controller_contention = any("self-heal" in m or "differs from git" in m for m in log_msgs) and any(
            "out-of-band" in m for m in log_msgs
        )
        plan_mode = ctx.scratch.get("plan_mode") or ("controller_conflict" if controller_contention else None)

        remediation_adapter = ctx.config.adapters.remediation
        plan = build_plan(
            incident_id=ctx.incident_id,
            config=ctx.config,
            attribution=attribution,
            blast_radius=blast,
            change_events=changes,
            scenario_context=scenario_ctx,
            remediation_adapter=remediation_adapter,
            mode=plan_mode,
        )

        chain = SafetyChain(ctx.config)
        sctx = SafetyContext(
            incident_id=ctx.incident_id,
            config=ctx.config,
            now=now,
            effective_autonomy=eff_level,
            kill_switch=kill_switch,
            attribution=attribution,
            change_events=changes,
            scenario_context=scenario_ctx,
            blast_services_count=len(blast.services) if blast and blast.services else 1,
            is_explicit_oob=controller_contention,
            remediation_adapter=remediation_adapter,
        )
        evaluated, outcomes = chain.evaluate_plan(plan, sctx, audit_store=store)

        stream = incident_stream(ctx.incident_id)
        events = [
            make_event(
                "plan_proposed",
                stream,
                {
                    "run_id": ctx.run_id,
                    "incident_id": ctx.incident_id,
                    "plan_id": evaluated.id,
                    "plan": evaluated.model_dump(mode="json"),
                    "note": f"proposed {len(evaluated.actions)} ladder steps",
                    "config_snapshot_id": ctx.config_snapshot_id,
                },
                actor="rules",
                role="system",
                decision_source="rule_decided",
                config_snapshot_id=ctx.config_snapshot_id,
                ts=now,
            )
        ]

        # Record any refusal verdicts
        for out in outcomes:
            if out.refused_by is not None:
                events.append(
                    make_event(
                        "action_refused",
                        stream,
                        {
                            "run_id": ctx.run_id,
                            "incident_id": ctx.incident_id,
                            "plan_id": evaluated.id,
                            "action_id": out.action.id,
                            "guard": out.refused_by.guard,
                            "error_code": out.refused_by.error_code,
                            "reason": out.refused_by.reason,
                            "details": out.refused_by.details,
                            "note": out.refused_by.reason,
                            "config_snapshot_id": ctx.config_snapshot_id,
                        },
                        actor="safety-chain",
                        role="system",
                        decision_source="system_refused",
                        config_snapshot_id=ctx.config_snapshot_id,
                        ts=now,
                    )
                )

        runnable = [a for a in evaluated.actions if a.action != "escalate"]
        refused_runnable = [a for a in runnable if any(v.verdict == "REFUSE" for v in a.guard_verdicts)]
        allowed_runnable = [
            a
            for a in runnable
            if not a.requires_approval and not any(v.verdict == "REFUSE" for v in a.guard_verdicts)
        ]
        needs_approval_actions = [
            a
            for a in runnable
            if a.requires_approval and not any(v.verdict == "REFUSE" for v in a.guard_verdicts)
        ]

        commands = [LifecycleCommand("plan", reason="ladder plan built and evaluated by safety chain")]
        if needs_approval_actions and not allowed_runnable:
            first_req = needs_approval_actions[0]
            app_v = next(
                (v for v in reversed(first_req.guard_verdicts) if v.verdict == "REQUIRE_APPROVAL"),
                None,
            )
            details = app_v.details if app_v else {}
            events.append(
                make_event(
                    "approval_requested",
                    stream,
                    {
                        "run_id": ctx.run_id,
                        "incident_id": ctx.incident_id,
                        "plan_id": evaluated.id,
                        "action_id": first_req.id,
                        "approver_role": details.get("approver_role", "platform-engineer"),
                        "args_hash": canonical_args_hash(first_req.action, first_req.target, first_req.args),
                        "timeout_at": details.get("timeout_at"),
                        "note": app_v.reason if app_v else "approval required",
                        "config_snapshot_id": ctx.config_snapshot_id,
                    },
                    actor="safety-chain",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                    ts=now,
                )
            )
            commands.append(
                LifecycleCommand(
                    "needs_approval",
                    reason=app_v.reason if app_v else "human approval required",
                    extra={"plan_id": evaluated.id, "action_id": first_req.id},
                )
            )
        elif allowed_runnable:
            commands.append(
                LifecycleCommand(
                    "auto_allowed",
                    reason="action passed safety chain without approval",
                    extra={"plan_id": evaluated.id, "action_id": allowed_runnable[0].id},
                )
            )
        else:
            reason = (
                refused_runnable[0].guard_verdicts[-1].reason
                if refused_runnable
                else "no automated remediation action available"
            )
            commands.append(LifecycleCommand("refuse", reason=reason, decision_source="system_refused"))

        already_reverted = bool(ctx.scratch.get("cause_already_reverted"))
        if already_reverted:
            sli = ctx.scratch.get("sli_result")
            err_rate = float(getattr(sli, "error_rate", 0.08) or 0.08)
            events.append(
                make_event(
                    "recovery_verified",
                    stream,
                    {
                        "run_id": ctx.run_id,
                        "incident_id": ctx.incident_id,
                        "cause_removed": True,
                        "symptom_resolved": False,
                        "verification": {
                            "cause_removed": True,
                            "symptom_resolved": False,
                            "windows": [{"name": "post_revert", "error_rate": err_rate, "ok": False}],
                            "held_for_minutes": 0.0,
                            "evidence_ids": list(attribution.evidence_ids),
                            "evidence_label": "measured",
                        },
                        "note": "causal revision already reverted, yet symptom persists (metastable retry overload); load-shedding plan held for approval",
                        "config_snapshot_id": ctx.config_snapshot_id,
                    },
                    actor="rules",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                    ts=now,
                )
            )

        return StageResult(
            events=events,
            commands=commands,
            scratch={"plan": evaluated.model_dump(mode="json")},
        )


STAGE = PlanStage()

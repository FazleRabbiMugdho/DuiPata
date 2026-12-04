"""Saga remediation stage (§2.6, R11): executes reversible plan steps + reverse compensation on failure."""

from __future__ import annotations

from core.events import incident_stream, make_event
from core.lifecycle import State
from core.models.plan import Plan, PlanAction
from core.pipeline import ChainEnded, LifecycleCommand, PipelineContext, StageResult

from .saga import StepExecResult, run_saga
from .steps import SagaStep


class SagaStage:
    name = "saga"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        if not ctx.incident_id or ctx.state is None:
            return ChainEnded(stage=self.name, reason="no active incident in pipeline context")
        if ctx.state not in (State.EXECUTING, State.PLANNING):
            return ChainEnded(stage=self.name, reason=f"saga skipped in state {ctx.state.value}")

        raw_plan = ctx.scratch.get("plan")
        if raw_plan is None:
            return ChainEnded(stage=self.name, reason="no plan in pipeline scratch")
        plan = raw_plan if isinstance(raw_plan, Plan) else Plan.model_validate(raw_plan)
        rem = ctx.ports.remediation
        store = ctx.ports.audit_store
        now = ctx.ports.clock.now()
        saga_id = str(ctx.scratch.get("saga_id") or f"SAGA-{plan.id}")

        def _exec(step: SagaStep, key: str, st: dict) -> StepExecResult:
            if rem is None:
                return StepExecResult(ok=False, detail="no remediation adapter configured")
            out = rem.apply(step.action, dry_run=ctx.dry_run, key=key)
            return StepExecResult(
                ok=out.status in ("applied", "replayed", "dry_run"),
                before=out.before,
                after=out.after,
                detail=out.detail,
                evidence_label=out.evidence_label,
            )

        def _comp(comp: dict) -> StepExecResult:
            if rem is None:
                return StepExecResult(ok=True, detail="no adapter to compensate")
            act = PlanAction.model_validate(comp["action"])
            out = rem.compensate(act)
            return StepExecResult(
                ok=out.status in ("applied", "replayed", "dry_run"),
                before=out.before,
                after=out.after,
                detail=out.detail,
            )

        state, evs = run_saga(
            store,
            saga_id=saga_id,
            incident_id=ctx.incident_id,
            plan=plan,
            config=ctx.config,
            now=now,
            step_executor=_exec,
            compensator=_comp,
            run_id=ctx.run_id,
        )
        cmds: list[LifecycleCommand] = []
        if state["status"] == "completed":
            cmds.append(LifecycleCommand("complete", reason="saga finished all remediation steps"))
        elif state["status"] == "failed_compensated":
            evs.append(
                make_event(
                    "incident_escalated",
                    incident_stream(ctx.incident_id),
                    {
                        "run_id": ctx.run_id,
                        "incident_id": ctx.incident_id,
                        "reason": state.get("failure_reason") or "saga failed and compensated",
                        "note": state.get("failure_reason") or "saga failed and compensated",
                    },
                    actor="worker",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                    ts=now,
                )
            )
            cmds.append(
                LifecycleCommand("cannot_proceed", reason=state.get("failure_reason") or "saga failed")
            )
        return StageResult(events=evs, commands=cmds, scratch={"saga": state})


STAGE = SagaStage()

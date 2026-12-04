"""Verification pipeline stage (R12)."""

from __future__ import annotations

from core.events import incident_stream
from core.lifecycle import State
from core.models.attribution import Attribution
from core.models.plan import PlanAction
from core.pipeline import ChainEnded, LifecycleCommand, PipelineContext, StageResult

from .verification import evaluate_verification


class VerifyStage:
    name = "verify"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        if not ctx.incident_id or ctx.state is None:
            return ChainEnded(stage=self.name, reason="no active incident in pipeline context")
        if ctx.state not in (State.EXECUTING, State.VERIFYING):
            return ChainEnded(stage=self.name, reason=f"verify stage skipped in state {ctx.state.value}")

        store = ctx.ports.audit_store
        now = ctx.ports.clock.now()
        events = list(store.read(incident_stream(ctx.incident_id))) if store else []
        prior_failures = sum(1 for e in events if e.type == "verification_failed")  # type: ignore[attr-defined]

        raw_attr = ctx.scratch.get("attribution")
        attr = (
            raw_attr
            if isinstance(raw_attr, Attribution)
            else (Attribution.model_validate(raw_attr) if raw_attr else None)
        )
        raw_act = ctx.scratch.get("executed_action")
        act = (
            raw_act
            if isinstance(raw_act, PlanAction)
            else (PlanAction.model_validate(raw_act) if raw_act else None)
        )

        live_val = ctx.scratch.get("live_value")
        if live_val is None and ctx.ports.remediation and act is not None:
            field = str((act.args or {}).get("field") or "config")
            live_val = ctx.ports.remediation.read_live(act.target, field)

        outcome = evaluate_verification(
            incident_id=ctx.incident_id,
            run_id=ctx.run_id,
            current_state=ctx.state,
            service=ctx.service or "payments-api",
            config=ctx.config,
            now=now,
            action=act,
            attribution=attr,
            live_value=live_val,
            post_action_observations=ctx.scratch.get("post_action_observations"),
            post_action_sli=ctx.scratch.get("post_action_sli"),
            prior_failures=prior_failures,
        )

        # Keep non-transition audit events; PipelineRunner executes lifecycle commands separately.
        audit_only = [e for e in outcome.events if e.type != "state_changed"]  # type: ignore[attr-defined]
        cmds: list[LifecycleCommand] = []
        if ctx.state == State.EXECUTING:
            cmds.append(LifecycleCommand("complete", reason="execution finished"))
        if outcome.passed:
            cmds.append(LifecycleCommand("verified", reason=outcome.reason))
        elif outcome.escalated:
            cmds.append(LifecycleCommand("recovery_failed_twice", reason=outcome.reason))
        else:
            cmds.append(LifecycleCommand("not_recovered", reason=outcome.reason))

        return StageResult(
            events=audit_only,
            commands=cmds,
            scratch={"verification": outcome.verification.model_dump(mode="json")},
        )


STAGE = VerifyStage()

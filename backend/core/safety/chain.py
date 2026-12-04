"""Chain of Responsibility safety gate (§2.6, §19)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.config import ConfigBundle
from core.models.plan import GuardVerdict, Plan, PlanAction
from core.safety.autonomy import effective_autonomy
from core.safety.failclosed import ensure_store_reachable
from core.safety.guards import REGISTRY, Guard, SafetyContext


@dataclass
class ChainOutcome:
    action: PlanAction
    verdicts: list[GuardVerdict] = field(default_factory=list)
    refused_by: GuardVerdict | None = None
    requires_approval: bool = False
    rewritten: bool = False


class SafetyChain:
    """Instantiates configured guards in config/safety_chain.yaml order and evaluates actions."""

    def __init__(
        self,
        config: ConfigBundle,
        registry: dict[str, type[Guard]] | None = None,
    ) -> None:
        self.config = config
        self.registry = registry if registry is not None else dict(REGISTRY)
        self.guards: list[Guard] = []
        for guard_id in config.safety_chain.chain:
            cls = self.registry.get(guard_id)
            if cls is None:
                raise KeyError(f"unknown safety guard '{guard_id}' in safety_chain.yaml")
            self.guards.append(cls())

    def evaluate_action(
        self,
        action: PlanAction,
        ctx: SafetyContext,
        *,
        audit_store: Any = None,
    ) -> ChainOutcome:
        if "fail_closed" in self.config.safety_chain.pre_gate and audit_store is not None:
            ensure_store_reachable(audit_store, ctx.now)

        if "kill_switch" in self.config.safety_chain.pre_gate and ctx.kill_switch:
            ctx.effective_autonomy = "L0"
        else:
            ctx.effective_autonomy = effective_autonomy(
                self.config, kill_switch=ctx.kill_switch, incident_level=ctx.effective_autonomy
            )

        current = action.model_copy(deep=True)
        verdicts: list[GuardVerdict] = []
        refused_by: GuardVerdict | None = None
        rewritten = False
        ctx.prior_requires_approval = False
        ladder_map = {lv.action: lv for lv in self.config.ladder.levels}

        for guard in self.guards:
            v = guard.check(current, ctx)
            verdicts.append(v)
            if v.verdict == "REQUIRE_APPROVAL":
                ctx.prior_requires_approval = True
                role = v.details.get("approver_role")
                if isinstance(role, str) and role:
                    ctx.required_approver_role = role
            elif v.verdict == "REWRITE":
                rewritten_to = v.details.get("rewritten_to")
                if isinstance(rewritten_to, str) and rewritten_to:
                    current.action = rewritten_to
                    lv = ladder_map.get(rewritten_to)
                    if lv:
                        current.ladder_level = lv.level
                        current.idempotency_class = lv.idempotency
                        current.reversibility = lv.reversible
                    rewritten = True
            elif v.verdict == "REFUSE":
                refused_by = v
                break

        requires_approval = (refused_by is None) and any(v.verdict == "REQUIRE_APPROVAL" for v in verdicts)
        current.guard_verdicts = verdicts
        current.requires_approval = requires_approval
        return ChainOutcome(
            action=current,
            verdicts=verdicts,
            refused_by=refused_by,
            requires_approval=requires_approval,
            rewritten=rewritten,
        )

    def evaluate_plan(
        self,
        plan: Plan,
        ctx: SafetyContext,
        *,
        audit_store: Any = None,
    ) -> tuple[Plan, list[ChainOutcome]]:
        outcomes: list[ChainOutcome] = []
        updated_actions: list[PlanAction] = []
        for act in plan.actions:
            res = self.evaluate_action(
                act,
                SafetyContext(
                    incident_id=ctx.incident_id,
                    config=ctx.config,
                    now=ctx.now,
                    effective_autonomy=ctx.effective_autonomy,
                    kill_switch=ctx.kill_switch,
                    attribution=ctx.attribution,
                    change_events=ctx.change_events,
                    scenario_context=ctx.scenario_context,
                    approvals=ctx.approvals,
                    blast_services_count=ctx.blast_services_count,
                    is_auto_execute=ctx.is_auto_execute,
                    is_explicit_oob=ctx.is_explicit_oob,
                    demo_override=ctx.demo_override,
                    idempotency_seen=ctx.idempotency_seen,
                    remediation_adapter=ctx.remediation_adapter,
                ),
                audit_store=audit_store,
            )
            outcomes.append(res)
            updated_actions.append(res.action)

        any_refused = any(o.refused_by is not None for o in outcomes)
        any_approval = any(o.requires_approval for o in outcomes)
        approval_state = plan.approval_state
        if any_refused and all(o.refused_by is not None or o.action.action == "escalate" for o in outcomes):
            approval_state = "escalated"
        elif any_approval:
            approval_state = "pending"
        else:
            approval_state = "not_required"

        updated = plan.model_copy(update={"actions": updated_actions, "approval_state": approval_state})
        return updated, outcomes

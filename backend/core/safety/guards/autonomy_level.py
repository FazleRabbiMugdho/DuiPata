"""Guard 7: autonomy_level (§2.6, §20)."""

from __future__ import annotations

from core.models.plan import GuardVerdict, PlanAction
from core.safety.autonomy import level_gte

from .base import SafetyContext


class AutonomyLevelGuard:
    id = "autonomy_level"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        # escalate is always permitted at any level (including L0) as a read/handoff operation.
        if action.action == "escalate":
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason="escalation to a human operator is always permitted",
                details={"effective_level": ctx.effective_autonomy, "action_class": "L0"},
            )

        action_class = ctx.config.agent.autonomy.per_action.get(action.action, "L1")
        effective = ctx.effective_autonomy
        approver = ctx.config.agent.approvals.approver_roles.get("default", "platform-engineer")
        details = {"effective_level": effective, "action_class": action_class, "approver_role": approver}

        if effective == "L0":
            code = "KILL_SWITCH_ACTIVE" if ctx.kill_switch else "AUTONOMY_L0"
            reason = (
                "kill switch is ON: every incident is dropped to L0 (observe only)"
                if ctx.kill_switch
                else "incident autonomy is L0 (observe only): writes are refused"
            )
            return GuardVerdict(
                guard=self.id, verdict="REFUSE", reason=reason, error_code=code, details=details
            )

        if action_class == "L3" and level_gte(effective, "L3"):
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"action class L3 allowed under effective autonomy {effective} (auto-execute, then report)",
                details=details,
            )

        return GuardVerdict(
            guard=self.id,
            verdict="REQUIRE_APPROVAL",
            reason=(
                f"action class {action_class} at effective autonomy {effective}: "
                f"named {approver} must approve exact args"
            ),
            error_code="APPROVAL_REQUIRED",
            details=details,
        )

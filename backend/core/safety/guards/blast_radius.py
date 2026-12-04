"""Guard 6: blast_radius (§2.6)."""

from __future__ import annotations

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext


class BlastRadiusGuard:
    id = "blast_radius"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        limit = ctx.config.ladder.max_blast_services
        touched = max(action.blast_radius, ctx.blast_services_count if action.action != "escalate" else 0)
        if action.action == "escalate":
            touched = 0
        if touched > limit:
            return GuardVerdict(
                guard=self.id,
                verdict="REQUIRE_APPROVAL",
                reason=f"target touches {touched} edge-path services (limit {limit})",
                error_code="APPROVAL_REQUIRED",
                details={
                    "approver_role": ctx.config.agent.approvals.approver_roles.get(
                        "default", "platform-engineer"
                    ),
                    "touched": touched,
                    "limit": limit,
                },
            )
        return GuardVerdict(
            guard=self.id,
            verdict="PASS",
            reason=f"{touched} service(s) touched, within limit {limit}",
            details={"touched": touched, "limit": limit},
        )

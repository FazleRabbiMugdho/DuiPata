"""Guard 5: idempotency (§2.6, §12)."""

from __future__ import annotations

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext


class IdempotencyGuard:
    id = "idempotency"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if ctx.idempotency_seen:
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason="idempotency key already applied; replay returns stored outcome",
                details={"replayed": True},
            )

        if action.idempotency_class in ("non_idempotent", "irreversible"):
            return GuardVerdict(
                guard=self.id,
                verdict="REQUIRE_APPROVAL",
                reason=f"action {action.action} is {action.idempotency_class} and requires human approval",
                error_code="APPROVAL_REQUIRED",
                details={
                    "approver_role": ctx.config.agent.approvals.approver_roles.get(
                        "default", "platform-engineer"
                    ),
                    "idempotency_class": action.idempotency_class,
                },
            )

        return GuardVerdict(
            guard=self.id,
            verdict="PASS",
            reason=f"{action.action} is idempotent and reversible",
            details={"idempotency_class": action.idempotency_class},
        )

"""Guard 8: approval (§2.6, §20)."""

from __future__ import annotations

import os
from datetime import timedelta

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext
from .helpers import canonical_args_hash, format_bst


class ApprovalGuard:
    id = "approval"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if action.action == "escalate" or not ctx.prior_requires_approval:
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason="no prior guard requires human approval for this action",
            )

        expected_hash = canonical_args_hash(action.action, action.target, action.args)
        required_role = ctx.required_approver_role

        for appr in ctx.approvals:
            if appr.decision != "approve":
                continue
            if appr.action_id is not None and appr.action_id != action.id:
                continue
            if appr.role != required_role:
                continue
            if appr.args_hash and appr.args_hash != expected_hash:
                continue
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason=f"approved by {appr.approver} ({appr.role}) for exact args hash {expected_hash[:12]}",
                details={"approver": appr.approver, "role": appr.role, "args_hash": expected_hash},
            )

        if os.environ.get("DUIPATA_DEMO", "0") == "1":
            timeout_delta = timedelta(seconds=ctx.config.agent.approvals.demo_timeout_seconds)
        else:
            timeout_delta = timedelta(minutes=ctx.config.agent.approvals.timeout_minutes)
        timeout_at = ctx.now + timeout_delta

        details = {
            "approver_role": required_role,
            "action_id": action.id,
            "args_hash": expected_hash,
            "timeout_at": timeout_at.isoformat(),
            "timeout_at_bst": format_bst(timeout_at),
            "state_retained": "AWAITING_APPROVAL",
        }
        reason = (
            f"no matching {required_role} approval for exact args; "
            f"holding in AWAITING_APPROVAL (escalates at {details['timeout_at_bst']})"
        )
        if ctx.is_auto_execute:
            return GuardVerdict(
                guard=self.id,
                verdict="REFUSE",
                reason=reason,
                error_code="APPROVAL_REQUIRED",
                details=details,
            )
        return GuardVerdict(
            guard=self.id,
            verdict="REQUIRE_APPROVAL",
            reason=reason,
            error_code="APPROVAL_REQUIRED",
            details=details,
        )

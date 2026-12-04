"""Guard 1: human_recency (§2.6, §12, §16 FAQ)."""

from __future__ import annotations

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext
from .helpers import format_bst, target_change_events


class HumanRecencyGuard:
    id = "human_recency"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if action.action == "escalate":
            return GuardVerdict(
                guard=self.id, verdict="PASS", reason="escalation never reverts a human change"
            )

        safety = ctx.config.slo.safety
        hold_minutes = safety.human_change_hold_minutes
        bots = set(safety.bot_principals)

        attr_ev = ctx.attribution.change_event if ctx.attribution else None
        relevant = target_change_events(action.target, ctx.change_events, attr_ev)

        latest_human_ev = None
        latest_human_ts = None
        latest_principal = None
        for ev in relevant:
            principal = ev.author or ev.merged_by or ""
            # A principal is human if it is non-empty, not unknown, and not a configured bot.
            if not principal or principal.lower().startswith("unknown") or principal in bots:
                continue
            # Also ignore bot substrings such as [bot]
            if "[bot]" in principal.lower():
                continue
            ts = ev.last_touch()
            if ts is None:
                continue
            if latest_human_ts is None or ts > latest_human_ts:
                latest_human_ts = ts
                latest_human_ev = ev
                latest_principal = principal

        if latest_human_ts is None or latest_human_ev is None or latest_principal is None:
            return GuardVerdict(
                guard=self.id,
                verdict="PASS",
                reason="no recent identified human change on this target",
            )

        age_minutes = max(0, int((ctx.now - latest_human_ts).total_seconds() // 60))
        changed_bst = format_bst(latest_human_ts)
        details = {
            "approver_role": ctx.config.agent.approvals.approver_roles.get("default", "platform-engineer"),
            "principal": latest_principal,
            "author": latest_human_ev.author,
            "merged_by": latest_human_ev.merged_by,
            "changed_at": latest_human_ts.isoformat(),
            "changed_at_bst": changed_bst,
            "age_minutes": age_minutes,
            "hold_minutes": hold_minutes,
            "offer": "review",
        }
        if age_minutes < hold_minutes:
            reason = (
                f"last human change by {latest_principal} at {changed_bst} "
                f"({age_minutes} min ago, hold {hold_minutes} min)"
            )
            if ctx.is_auto_execute:
                return GuardVerdict(
                    guard=self.id,
                    verdict="REFUSE",
                    reason=reason,
                    error_code="RECENT_HUMAN_CHANGE",
                    details=details,
                )
            return GuardVerdict(
                guard=self.id,
                verdict="REQUIRE_APPROVAL",
                reason=reason,
                error_code="RECENT_HUMAN_CHANGE",
                details=details,
            )

        return GuardVerdict(
            guard=self.id,
            verdict="PASS",
            reason=f"last human change by {latest_principal} was {age_minutes} min ago (>= {hold_minutes} min)",
            details=details,
        )

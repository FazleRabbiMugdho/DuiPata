"""Guard 2: emergency (§2.6, §16 FAQ)."""

from __future__ import annotations

import re

from core.models.plan import GuardVerdict, PlanAction

from .base import SafetyContext
from .helpers import target_change_events


class EmergencyGuard:
    id = "emergency"

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict:
        if action.action == "escalate":
            return GuardVerdict(
                guard=self.id, verdict="PASS", reason="escalation does not discard emergency work"
            )

        safety = ctx.config.slo.safety
        pattern_str = ctx.scenario_context.get("declared_emergency_pattern") or safety.emergency_pattern
        pat = re.compile(pattern_str)
        chg_pat = re.compile(safety.change_record_pattern)

        attr_ev = ctx.attribution.change_event if ctx.attribution else None
        relevant = target_change_events(action.target, ctx.change_events, attr_ev)

        matched_reasons: list[str] = []
        matched_record: str | None = None
        matched_sha: str | None = None

        for ev in relevant:
            if ev.is_emergency:
                matched_reasons.append("is_emergency=true")
                matched_sha = matched_sha or ev.commit_sha
            if ev.message and pat.search(ev.message):
                matched_reasons.append(f"commit message matches {pattern_str}")
                matched_sha = matched_sha or ev.commit_sha
            if ev.change_record:
                matched_record = ev.change_record
                matched_reasons.append(f"change_record={ev.change_record}")
            elif ev.message and chg_pat.search(ev.message):
                m = chg_pat.search(ev.message)
                if m:
                    matched_record = m.group(0)
                    matched_reasons.append(f"message references {matched_record}")

        # LLM intent `deliberate_mitigation` may ADD this requirement, never remove it.
        if ctx.attribution and ctx.attribution.intent == "deliberate_mitigation":
            matched_reasons.append("intent=deliberate_mitigation")

        if matched_reasons:
            deduped = list(dict.fromkeys(matched_reasons))
            return GuardVerdict(
                guard=self.id,
                verdict="REQUIRE_APPROVAL",
                reason="declared emergency change: " + ", ".join(deduped),
                error_code="APPROVAL_REQUIRED",
                details={
                    "approver_role": ctx.config.agent.approvals.approver_roles.get(
                        "default", "platform-engineer"
                    ),
                    "pattern": pattern_str,
                    "change_record": matched_record,
                    "commit_sha": matched_sha,
                    "signals": deduped,
                },
            )

        return GuardVerdict(
            guard=self.id,
            verdict="PASS",
            reason=f"no {pattern_str} marker or change record on target",
        )

"""Budget guardrail: steps, tool calls, tokens, wall clock, actions/hour, and identical-plan loop stop (LLM-F5.x)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from core.config import BudgetsCfg
from core.models.agent import GuardrailDecision


def canonical_plan_digest(plan_payload: dict[str, Any]) -> str:
    """Canonical SHA-256 of plan action fields so repeated identical plans are caught reliably."""
    relevant = {
        k: plan_payload[k]
        for k in sorted(plan_payload)
        if k in ("action", "target", "field", "to_value", "ladder_level", "args", "idempotency_key")
    }
    raw = json.dumps(relevant or plan_payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass
class BudgetTracker:
    steps: int = 0
    tool_calls: int = 0
    tokens: int = 0
    wall_clock_seconds: float = 0.0
    plan_counts: dict[str, int] = field(default_factory=dict)
    actions_this_hour: int = 0


def check_budget(
    tracker: BudgetTracker,
    budgets: BudgetsCfg,
    *,
    plan_payload: dict[str, Any] | None = None,
    is_write_action: bool = False,
) -> GuardrailDecision:
    if tracker.steps >= budgets.max_agent_steps:
        return GuardrailDecision(
            layer="budget",
            verdict="reject",
            reason=f"max_agent_steps ({budgets.max_agent_steps}) reached",
        )
    if tracker.tool_calls >= budgets.max_tool_calls:
        return GuardrailDecision(
            layer="budget",
            verdict="reject",
            reason=f"max_tool_calls ({budgets.max_tool_calls}) reached",
        )
    if tracker.tokens >= budgets.max_tokens:
        return GuardrailDecision(
            layer="budget",
            verdict="reject",
            reason=f"max_tokens ({budgets.max_tokens}) reached",
        )
    if tracker.wall_clock_seconds >= budgets.max_wall_clock_seconds:
        return GuardrailDecision(
            layer="budget",
            verdict="reject",
            reason=f"max_wall_clock_seconds ({budgets.max_wall_clock_seconds}s) reached",
        )
    if is_write_action and tracker.actions_this_hour >= budgets.max_actions_per_hour:
        return GuardrailDecision(
            layer="budget",
            verdict="reject",
            reason=f"max_actions_per_hour ({budgets.max_actions_per_hour}) reached",
        )
    if plan_payload is not None:
        digest = canonical_plan_digest(plan_payload)
        count = tracker.plan_counts.get(digest, 0) + 1
        tracker.plan_counts[digest] = count
        if count > budgets.max_identical_plans:
            return GuardrailDecision(
                layer="budget",
                verdict="reject",
                reason=f"identical plan repeated {count} times (limit max_identical_plans={budgets.max_identical_plans})",
            )
    return GuardrailDecision(
        layer="budget",
        verdict="allow",
        reason=f"step {tracker.steps + 1}/{budgets.max_agent_steps} within budget",
    )

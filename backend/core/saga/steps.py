"""Saga step definitions for multi-step GitOps PR and mitigation execution (§2.6, R11)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.models.plan import Plan, PlanAction


@dataclass
class SagaStep:
    step_id: str
    kind: str  # "apply_action" | "open_pr" | "await_ci" | "merge_pr" | "await_sync"
    action: PlanAction
    reversible: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def key(self, saga_id: str) -> str:
        return f"{saga_id}:{self.step_id}"


def build_saga_steps(saga_id: str, plan: Plan, target_action: PlanAction | None = None) -> list[SagaStep]:
    """Expand a plan (or selected action) into ordered idempotent saga steps."""
    selected: list[PlanAction]
    if target_action is not None:
        selected = [target_action]
    else:
        selected = [a for a in plan.actions if a.action != "escalate"]

    steps: list[SagaStep] = []
    for act in selected:
        if act.action in ("open_revert_pr", "field_level_change"):
            steps.extend(
                [
                    SagaStep(step_id=f"open_pr:{act.id}", kind="open_pr", action=act, reversible=True),
                    SagaStep(step_id=f"await_ci:{act.id}", kind="await_ci", action=act, reversible=False),
                    SagaStep(step_id=f"merge_pr:{act.id}", kind="merge_pr", action=act, reversible=True),
                    SagaStep(step_id=f"await_sync:{act.id}", kind="await_sync", action=act, reversible=False),
                ]
            )
        else:
            steps.append(
                SagaStep(
                    step_id=f"apply:{act.id}",
                    kind="apply_action",
                    action=act,
                    reversible=bool(act.reversibility),
                )
            )
    return steps

"""Reverse-order Saga compensation planner (§18 / Prompt 3)."""

from __future__ import annotations

from typing import Any


def build_compensation_sequence(saga_id: str, completed_steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Given completed steps in execution order, emit reverse-order compensation records.
    Only reversible side-effecting steps (`apply_action`, `open_pr`, `merge_pr`) require compensation.
    If `merge_pr` already ran for an action, compensating `merge_pr` supersedes closing `open_pr` separately.
    """
    merged_actions = {s["action_id"] for s in completed_steps if s.get("kind") == "merge_pr"}
    comps: list[dict[str, Any]] = []
    for step in reversed(completed_steps):
        if not step.get("reversible", True):
            continue
        kind = step.get("kind")
        if kind == "open_pr" and step.get("action_id") in merged_actions:
            continue
        if kind not in ("apply_action", "merge_pr", "open_pr"):
            continue
        comps.append(
            {
                "comp_key": f"{saga_id}:comp:{step['step_id']}",
                "step_id": step["step_id"],
                "kind": kind,
                "action_id": step.get("action_id"),
                "action": step.get("action"),
                "result": step.get("result") or {},
            }
        )
    return comps

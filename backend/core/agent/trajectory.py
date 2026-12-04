"""Trajectory step records and reconstruction from AuditStore events."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from core.events import EventBase, make_event
from core.models.agent import GuardrailDecision, TrajectoryStep


def digest_json(payload: Any) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def build_step_record(
    *,
    incident_id: str,
    step: int,
    role: str,
    input_payload: Any,
    reasoning_summary: str,
    tool: str | None,
    args: dict[str, Any] | None,
    result_payload: Any,
    guardrail_decisions: list[GuardrailDecision],
    duration_ms: int = 0,
    tokens_in: int = 0,
    tokens_out: int = 0,
    ts: datetime | None = None,
) -> TrajectoryStep:
    summary = (reasoning_summary or "").strip()[:300]
    return TrajectoryStep(
        incident_id=incident_id,
        step=step,
        role=role,  # type: ignore[arg-type]
        input_digest=digest_json(input_payload),
        reasoning_summary=summary,
        tool=tool,
        args=args,
        result_digest=digest_json(result_payload) if result_payload is not None else None,
        guardrail_decisions=guardrail_decisions,
        duration_ms=max(0, int(duration_ms)),
        tokens_in=max(0, int(tokens_in)),
        tokens_out=max(0, int(tokens_out)),
        ts=ts or datetime.now(UTC),
    )


def step_to_event(
    step_rec: TrajectoryStep,
    *,
    run_id: str | None = None,
    config_snapshot_id: str | None = None,
    decision_source: str = "ai_proposed",
) -> EventBase:
    return make_event(
        "agent_step_recorded",
        f"incident:{step_rec.incident_id}",
        {
            "run_id": run_id,
            "incident_id": step_rec.incident_id,
            "trajectory": step_rec.model_dump(mode="json"),
            "step": step_rec.step,
            "role": step_rec.role,
            "tool": step_rec.tool,
            "note": step_rec.reasoning_summary,
        },
        actor="auto-agent",
        role="agent",
        decision_source=decision_source,  # type: ignore[arg-type]
        config_snapshot_id=config_snapshot_id,
    )


def load_trajectory(audit_store: Any, incident_id: str) -> list[TrajectoryStep]:
    """Rebuild an incident's ordered trajectory from its immutable event stream."""
    if audit_store is None:
        return []
    events = audit_store.read(f"incident:{incident_id}")
    steps: list[TrajectoryStep] = []
    for ev in events:
        if ev.type == "agent_step_recorded":  # type: ignore[attr-defined]
            raw = ev.payload.get("trajectory")
            if isinstance(raw, dict):
                steps.append(TrajectoryStep.model_validate(raw))
    steps.sort(key=lambda s: s.step)
    return steps

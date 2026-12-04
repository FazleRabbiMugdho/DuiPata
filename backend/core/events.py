"""DomainEvent: discriminated union on `type` (§4.0.5). Observer pattern: subscribers get these, never a stage."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Union

from pydantic import Field, TypeAdapter, create_model, model_validator

from .models.base import DModel, utcnow

DecisionSource = Literal["ai_proposed", "rule_decided", "human_confirmed", "system_refused", "system"]

EVENT_TYPES: dict[str, tuple[str, ...]] = {
    "statement": (
        "incident_detected",
        "indicator_computed",
        "cause_attributed",
        "cause_declined",
        "severity_changed",
        "plan_proposed",
        "approval_requested",
        "action_executed",
        "action_replayed",
        "action_refused",
        "recovery_verified",
        "incident_resolved",
        "incident_escalated",
    ),
    "lifecycle_human": (
        "state_changed",
        "approval_granted",
        "approval_rejected",
        "approval_timed_out",
        "plan_edited",
        "attribution_confirmed",
        "attribution_corrected",
        "review_requested",
        "incident_resumed",
        "incident_reopened",
        "closure_refused",
        "verification_failed",
        "autonomy_changed",
        "kill_switch_toggled",
        "agent_taken_over",
    ),
    "pipeline_evidence": (
        "scenario_replay_requested",
        "evidence_collected",
        "ingest_gap_detected",
        "source_status_changed",
        "stage_completed",
        "chain_ended",
    ),
    "agent_guardrails": (
        "agent_step_recorded",
        "injection_flagged",
        "guardrail_rejected",
        "ai_unavailable",
        "agent_budget_exhausted",
    ),
    "remediation": (
        "saga_step_completed",
        "saga_compensated",
        "controller_conflict_detected",
        "pr_opened",
        "pr_merged",
        "sync_confirmed",
        "self_heal_reverted",
    ),
    "platform_learning": (
        "alert_fired",
        "alert_cleared",
        "config_snapshot_loaded",
        "adapter_swapped",
        "correction_recorded",
        "calibration_computed",
    ),
}
ALL_EVENT_TYPES: tuple[str, ...] = tuple(t for group in EVENT_TYPES.values() for t in group)

_PAYLOAD_ALWAYS = ("run_id", "note", "config_snapshot_id")


class EventBase(DModel):
    stream_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    actor: str = "system"
    role: str = "system"
    decision_source: DecisionSource = "system"
    config_snapshot_id: str | None = None
    ts: datetime = Field(default_factory=utcnow)

    @model_validator(mode="after")
    def _payload_always(self) -> EventBase:
        for key in _PAYLOAD_ALWAYS:
            self.payload.setdefault(key, self.config_snapshot_id if key == "config_snapshot_id" else None)
        return self


def _build(t: str) -> type[EventBase]:
    name = "".join(p.capitalize() for p in t.split("_")) + "Event"
    return create_model(name, __base__=EventBase, type=(Literal[t], t))  # type: ignore[call-overload]


EVENT_CLASSES: dict[str, type[EventBase]] = {t: _build(t) for t in ALL_EVENT_TYPES}
DomainEvent = Annotated[Union[tuple(EVENT_CLASSES.values())], Field(discriminator="type")]  # noqa: UP007


def make_event(type_: str, stream_id: str, payload: dict[str, Any] | None = None, **kw: Any) -> EventBase:
    """Build an event by type name; unknown types raise KeyError so typos fail loudly."""
    return EVENT_CLASSES[type_](stream_id=stream_id, payload=dict(payload or {}), **kw)


def incident_stream(incident_id: str) -> str:
    return f"incident:{incident_id}"


_ADAPTER: TypeAdapter[Any] = TypeAdapter(DomainEvent)


def parse_event(data: dict[str, Any]) -> EventBase:
    """Validate a stored/serialised event back into its typed class (used by stores and replay)."""
    return _ADAPTER.validate_python(data)

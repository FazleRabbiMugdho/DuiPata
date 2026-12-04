"""Shared safety-chain context and Guard protocol (Chain of Responsibility, §19)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from core.config import ConfigBundle
from core.models.action import Approval
from core.models.attribution import Attribution
from core.models.plan import GuardVerdict, PlanAction
from core.models.telemetry import ChangeEvent


@dataclass
class SafetyContext:
    incident_id: str
    config: ConfigBundle
    now: datetime
    effective_autonomy: str
    kill_switch: bool = False
    attribution: Attribution | None = None
    change_events: list[ChangeEvent] = field(default_factory=list)
    scenario_context: dict[str, Any] = field(default_factory=dict)
    approvals: list[Approval] = field(default_factory=list)
    blast_services_count: int = 1
    is_auto_execute: bool = False
    is_explicit_oob: bool = False
    demo_override: bool = False
    idempotency_seen: bool = False
    remediation_adapter: str = "simulated"
    prior_requires_approval: bool = False
    required_approver_role: str = "platform-engineer"


class Guard(Protocol):
    id: str

    def check(self, action: PlanAction, ctx: SafetyContext) -> GuardVerdict: ...

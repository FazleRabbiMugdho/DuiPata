"""Guard registry: adding a guard = a new file + one entry here + one entry in config/safety_chain.yaml."""

from __future__ import annotations

from .approval import ApprovalGuard
from .autonomy_level import AutonomyLevelGuard
from .base import Guard, SafetyContext
from .blast_radius import BlastRadiusGuard
from .emergency import EmergencyGuard
from .human_recency import HumanRecencyGuard
from .idempotency import IdempotencyGuard
from .self_heal_ownership import SelfHealOwnershipGuard
from .sync_window import SyncWindowGuard

REGISTRY: dict[str, type[Guard]] = {
    "human_recency": HumanRecencyGuard,
    "emergency": EmergencyGuard,
    "self_heal_ownership": SelfHealOwnershipGuard,
    "sync_window": SyncWindowGuard,
    "idempotency": IdempotencyGuard,
    "blast_radius": BlastRadiusGuard,
    "autonomy_level": AutonomyLevelGuard,
    "approval": ApprovalGuard,
}

__all__ = [
    "ApprovalGuard",
    "AutonomyLevelGuard",
    "BlastRadiusGuard",
    "EmergencyGuard",
    "Guard",
    "HumanRecencyGuard",
    "IdempotencyGuard",
    "REGISTRY",
    "SafetyContext",
    "SelfHealOwnershipGuard",
    "SyncWindowGuard",
]

"""Autonomy level helpers (§2.6, §20)."""

from __future__ import annotations

from typing import Literal

from core.config import ConfigBundle

AutonomyLevel = Literal["L0", "L1", "L2", "L3"]
LEVEL_ORDER: dict[str, int] = {"L0": 0, "L1": 1, "L2": 2, "L3": 3}


def level_gte(a: str, b: str) -> bool:
    return LEVEL_ORDER.get(a, 0) >= LEVEL_ORDER.get(b, 0)


def effective_autonomy(
    config: ConfigBundle,
    *,
    kill_switch: bool | None = None,
    default_level: str | None = None,
    incident_level: str | None = None,
) -> AutonomyLevel:
    ks = config.agent.autonomy.kill_switch if kill_switch is None else kill_switch
    if ks:
        return "L0"
    lvl = incident_level or default_level or config.agent.autonomy.default
    return lvl if lvl in LEVEL_ORDER else "L1"  # type: ignore[return-value]

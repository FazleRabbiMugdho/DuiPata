"""Typed identifiers. Incident, run, plan and action ids are generated; evidence ids come from sources."""

from __future__ import annotations

import secrets
from typing import Annotated

from pydantic import StringConstraints

_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"

IncidentId = Annotated[str, StringConstraints(pattern=r"^INC-[A-Z2-7]{6}$")]
RunId = Annotated[str, StringConstraints(pattern=r"^RUN-[A-Z2-7]{8}$")]
PlanId = Annotated[str, StringConstraints(pattern=r"^PLAN-[A-Z2-7]{6}$")]
ActionId = Annotated[str, StringConstraints(pattern=r"^ACT-[A-Z2-7]{6}$")]
# Evidence ids are source ids (MET-, LOG-, SPN-, commit SHAs, REQ-00001). Never rewritten.
EvidenceId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


def _gen(prefix: str, n: int) -> str:
    return f"{prefix}-" + "".join(secrets.choice(_B32) for _ in range(n))


def new_incident_id() -> str:
    return _gen("INC", 6)


def new_run_id() -> str:
    return _gen("RUN", 8)


def new_plan_id() -> str:
    return _gen("PLAN", 6)


def new_action_id() -> str:
    return _gen("ACT", 6)

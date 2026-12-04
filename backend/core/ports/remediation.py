from __future__ import annotations

from typing import Any, Protocol

from core.models.plan import PlanAction

from .types import ActionOutcome


class Remediation(Protocol):
    def apply(self, action: PlanAction, dry_run: bool, key: str) -> ActionOutcome: ...

    def read_live(self, object: str, field: str) -> Any: ...

    def compensate(self, action: PlanAction) -> ActionOutcome: ...

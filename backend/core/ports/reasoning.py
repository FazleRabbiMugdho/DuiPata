from __future__ import annotations

from typing import Any, Protocol

from .types import RawModelOutput


class Reasoning(Protocol):
    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput: ...

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput: ...

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput: ...

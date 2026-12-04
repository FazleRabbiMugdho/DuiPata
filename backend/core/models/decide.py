from __future__ import annotations

from typing import Literal

from pydantic import Field

from .base import DModel


class BlastRadius(DModel):
    services: list[str] = Field(default_factory=list)
    routes: list[str] = Field(default_factory=list)
    merchants: list[str] = Field(default_factory=list)
    user_visible_requests: int = 0
    user_visible_error_rate: float = 0.0
    internal_error_rate: float = 0.0
    amplification: float | None = None
    sample: bool = False


class Severity(DModel):
    level: Literal["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"]
    reason: str
    threshold: str | None = None

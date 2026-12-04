from __future__ import annotations

from datetime import datetime
from typing import Protocol

from core.models.telemetry import ChangeEvent


class ChangeEventPort(Protocol):
    def list_changes(
        self,
        start: datetime,
        end: datetime,
        sources: list[str] | None = None,
        object: str | None = None,
        run_id: str | None = None,
    ) -> list[ChangeEvent]: ...

    def get_revision(self, revision_id: str, run_id: str | None = None) -> ChangeEvent | None: ...

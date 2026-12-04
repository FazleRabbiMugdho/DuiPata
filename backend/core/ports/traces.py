from __future__ import annotations

from datetime import datetime
from typing import Protocol

from .types import FixtureQuery, TraceResult


class TraceQuery(Protocol):
    def get_trace(self, trace_id: str) -> TraceResult: ...

    def search(self, q: str | FixtureQuery, start: datetime, end: datetime) -> TraceResult: ...

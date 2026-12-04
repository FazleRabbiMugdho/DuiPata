from __future__ import annotations

from datetime import datetime
from typing import Protocol

from .types import FixtureQuery, MetricResult


class MetricsQuery(Protocol):
    def query(
        self, q: str | FixtureQuery, start: datetime, end: datetime, step: int = 60
    ) -> MetricResult: ...

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from .types import FixtureQuery, LogResult


class LogQuery(Protocol):
    def query(self, q: str | FixtureQuery, start: datetime, end: datetime, limit: int = 200) -> LogResult: ...

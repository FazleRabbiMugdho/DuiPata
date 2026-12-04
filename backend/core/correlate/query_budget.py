"""Bounded query amplification (§14C): every query is counted, logged, and capped per correlation cycle."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class BudgetReached(RuntimeError):
    pass


@dataclass
class QueryLogEntry:
    port: str
    query_text: str
    rows: int
    duration_ms: int

    def as_text(self) -> str:
        return f"{self.port}: {self.query_text}  [{self.rows} rows, {self.duration_ms} ms]"


@dataclass
class QueryBudget:
    cap: int
    log: list[QueryLogEntry] = field(default_factory=list)

    @property
    def used(self) -> int:
        return len(self.log)

    def run(
        self, port: str, call: Callable[[], Any], rows_of: Callable[[Any], int], text_of: Callable[[Any], str]
    ) -> Any:
        """Run one query through the cap. Raises BudgetReached BEFORE the call when the cap is spent."""
        if self.used >= self.cap:
            raise BudgetReached(f"query budget reached ({self.cap} queries)")
        t0 = time.perf_counter()
        res = call()
        self.log.append(
            QueryLogEntry(port, text_of(res), rows_of(res), int((time.perf_counter() - t0) * 1000))
        )
        return res

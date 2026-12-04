from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta


class FixtureClock:
    """now = bundle context.decision_time or window.end, settable per run (recency rules match the statement)."""

    def __init__(self, now: datetime | None = None) -> None:
        self._now = now
        self._lock = threading.Lock()

    def set(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise ValueError("clock needs an aware datetime")
        with self._lock:
            self._now = now.astimezone(UTC)

    def advance(self, **kw: float) -> datetime:
        with self._lock:
            self._now = (self._now or datetime.now(UTC)) + timedelta(**kw)
            return self._now

    def now(self) -> datetime:
        with self._lock:
            return self._now or datetime.now(UTC)

"""Source status (R7): OK -> DEGRADED -> DOWN from consecutive probe failures, with the since-time and a degraded-window label."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

Status = Literal["OK", "DEGRADED", "DOWN"]


@dataclass
class SourceState:
    name: str
    status: Status = "OK"
    since: datetime | None = None
    failures: int = 0
    detail: str = ""
    gaps: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Change:
    name: str
    before: Status
    after: Status
    at: datetime
    detail: str


class SourceMonitor:
    """Feed it probe results; it reports only real transitions, so alerts and events never repeat."""

    def __init__(self, degraded_after: int = 1, down_after: int = 3) -> None:
        self.degraded_after, self.down_after = degraded_after, down_after
        self.states: dict[str, SourceState] = {}

    def state(self, name: str) -> SourceState:
        return self.states.setdefault(name, SourceState(name))

    def observe(self, name: str, ok: bool, now: datetime, detail: str = "") -> Change | None:
        st = self.state(name)
        before = st.status
        st.failures = 0 if ok else st.failures + 1
        after: Status = (
            "OK"
            if ok
            else (
                "DOWN"
                if st.failures >= self.down_after
                else "DEGRADED"
                if st.failures >= self.degraded_after
                else "OK"
            )
        )
        st.detail = detail
        if after == before:
            return None
        st.status = after
        st.since = None if after == "OK" else (st.since or now)
        return Change(name, before, after, now, detail)

    def label(self, name: str, tz_label: str = "BST") -> str | None:
        """'degraded: collector down since 02:31:10 BST' for windows computed while a source was impaired."""
        st = self.state(name)
        if st.status == "OK" or st.since is None:
            return None
        from datetime import timedelta

        local = (st.since + timedelta(hours=6)).strftime("%H:%M:%S")
        return f"degraded: {name} {st.status.lower()} since {local} {tz_label}"

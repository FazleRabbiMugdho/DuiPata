from __future__ import annotations

from typing import Protocol

from core.events import EventBase


class Notification(Protocol):
    def notify(self, event: EventBase) -> None: ...

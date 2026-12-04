"""Structured logging Notification adapter (`log`), idempotent across outbox retries."""

from __future__ import annotations

import logging
from typing import Any

from core.config import ConfigBundle
from core.events import EventBase

LOGGER = logging.getLogger("duipata.notification")


class LogNotification:
    name = "log"

    def __init__(self, config: ConfigBundle, *, audit_store: Any = None, **_: Any) -> None:
        self.config = config
        self.store = audit_store
        self.sent_keys: set[str] = set()
        self.sent_events: list[dict[str, Any]] = []

    def notify(self, event: EventBase) -> None:
        etype = getattr(event, "type", event.payload.get("type", "event"))
        idem_key = f"{event.stream_id}:{etype}:{event.payload.get('incident_id', '')}:{event.ts.isoformat()}"
        if idem_key in self.sent_keys:
            return
        if self.store is not None:
            existing = self.store.platform_state_get(f"notif_sent:{idem_key}")
            if existing is not None:
                self.sent_keys.add(idem_key)
                return
            self.store.platform_state_set(
                f"notif_sent:{idem_key}",
                {"key": idem_key, "stream_id": event.stream_id, "type": etype, "ts": event.ts.isoformat()},
            )
        self.sent_keys.add(idem_key)
        rec = {
            "channel": "log",
            "type": etype,
            "stream_id": event.stream_id,
            "actor": event.actor,
            "note": event.payload.get("note") or event.payload.get("reason") or "",
        }
        self.sent_events.append(rec)
        LOGGER.info("NOTIFY %s", rec)

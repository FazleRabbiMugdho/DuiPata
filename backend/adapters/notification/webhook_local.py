"""Local webhook Notification adapter (`webhook_local`), idempotent across retries."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

from core.config import ConfigBundle
from core.events import EventBase

LOGGER = logging.getLogger("duipata.notification.webhook")


class WebhookLocalNotification:
    name = "webhook_local"

    def __init__(
        self,
        config: ConfigBundle,
        *,
        audit_store: Any = None,
        url: str | None = None,
        timeout_seconds: float = 2.0,
        **_: Any,
    ) -> None:
        self.config = config
        self.store = audit_store
        self.url = url if url is not None else os.environ.get("DUIPATA_WEBHOOK_URL", "")
        self.timeout_seconds = timeout_seconds
        self.sent_keys: set[str] = set()
        self.deliveries: list[dict[str, Any]] = []

    def notify(self, event: EventBase) -> None:
        etype = getattr(event, "type", event.payload.get("type", "event"))
        idem_key = f"{event.stream_id}:{etype}:{event.payload.get('incident_id', '')}:{event.ts.isoformat()}"
        if idem_key in self.sent_keys:
            return
        if self.store is not None and self.store.platform_state_get(f"notif_sent:{idem_key}") is not None:
            self.sent_keys.add(idem_key)
            return

        body = {
            "type": etype,
            "stream_id": event.stream_id,
            "actor": event.actor,
            "ts": event.ts.isoformat(),
            "payload": event.payload,
        }
        status_code: int | None = None
        if self.url:
            try:
                resp = httpx.post(self.url, json=body, timeout=self.timeout_seconds)
                status_code = resp.status_code
            except httpx.HTTPError as exc:
                LOGGER.warning("webhook_local post failed (%s): %s", self.url, exc)

        self.sent_keys.add(idem_key)
        self.deliveries.append({"url": self.url or "local://noop", "status_code": status_code, "body": body})
        if self.store is not None:
            self.store.platform_state_set(
                f"notif_sent:{idem_key}",
                {"key": idem_key, "url": self.url or "local://noop", "status_code": status_code},
            )

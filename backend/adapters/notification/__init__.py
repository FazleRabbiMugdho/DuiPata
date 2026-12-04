"""Notification adapter registry (`log`, `webhook_local`)."""

from .log import LogNotification
from .webhook_local import WebhookLocalNotification

REGISTRY: dict = {
    "log": LogNotification,
    "webhook_local": WebhookLocalNotification,
}

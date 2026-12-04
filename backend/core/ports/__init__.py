"""The ten ports (§2.3). Protocols only: adapters live in backend/adapters and are chosen by config/adapters.yaml."""

from .audit_store import AuditStore
from .changes import ChangeEventPort
from .clock import Clock
from .incident_command import IncidentCommand
from .logs import LogQuery
from .metrics import MetricsQuery
from .notification import Notification
from .reasoning import Reasoning
from .remediation import Remediation
from .traces import TraceQuery
from .types import FixtureQuery

PORT_NAMES = (
    "metrics",
    "logs",
    "traces",
    "changes",
    "remediation",
    "reasoning",
    "notification",
    "audit_store",
    "clock",
)
__all__ = [
    "PORT_NAMES",
    "AuditStore",
    "ChangeEventPort",
    "Clock",
    "FixtureQuery",
    "IncidentCommand",
    "LogQuery",
    "MetricsQuery",
    "Notification",
    "Reasoning",
    "Remediation",
    "TraceQuery",
]

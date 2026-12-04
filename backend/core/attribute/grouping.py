"""Alert storm grouping (Scenario O, R10): collapse multi-service alerts sharing an upstream into one incident."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class ServiceAlert:
    service: str
    ts: datetime
    upstream: str | None = None
    severity: str = "SEV-1"
    summary: str = ""


@dataclass(frozen=True)
class AlertGroup:
    primary_service: str
    shared_upstream: str | None
    linked_services: list[str] = field(default_factory=list)
    alerts: list[ServiceAlert] = field(default_factory=list)
    reason: str = ""


def _edge_upstream_map(context: dict[str, Any]) -> dict[str, set[str]]:
    """Build adjacency map caller -> upstreams from fixture context.edge_path."""
    ep = context.get("edge_path")
    adj: dict[str, set[str]] = {}
    if isinstance(ep, dict):
        for k, v in ep.items():
            if isinstance(v, list):
                adj.setdefault(str(k), set()).update(str(x) for x in v)
    elif isinstance(ep, list):
        # e.g. ["gateway-edge", "payments-api", "ledger-service"] or list of edges
        for i in range(len(ep) - 1):
            a, b = ep[i], ep[i + 1]
            if isinstance(a, str) and isinstance(b, str):
                adj.setdefault(a, set()).add(b)
            elif isinstance(a, str) and isinstance(b, list):
                adj.setdefault(a, set()).update(str(x) for x in b)
    return adj


def group_alert_storm(
    alerts: list[ServiceAlert],
    *,
    window_seconds: int,
    context: dict[str, Any],
    primary_upstream: str | None = None,
) -> list[AlertGroup]:
    """Collapse alerts within `window_seconds` sharing a constrained upstream in the dependency graph."""
    if not alerts:
        return []
    ordered = sorted(alerts, key=lambda a: a.ts)
    adj = _edge_upstream_map(context)
    groups: list[AlertGroup] = []

    for alert in ordered:
        target_up = alert.upstream or primary_upstream
        placed = False
        for grp in groups:
            first_ts = grp.alerts[0].ts
            if abs((alert.ts - first_ts).total_seconds()) > window_seconds:
                continue
            same_upstream = target_up is not None and grp.shared_upstream == target_up
            downstream_of_same = grp.shared_upstream is not None and grp.shared_upstream in adj.get(
                alert.service, set()
            )
            if same_upstream or downstream_of_same or (target_up is None and grp.shared_upstream is not None):
                grp.alerts.append(alert)
                if alert.service not in grp.linked_services and alert.service != grp.primary_service:
                    grp.linked_services.append(alert.service)
                placed = True
                break
        if not placed:
            groups.append(
                AlertGroup(
                    primary_service=alert.service,
                    shared_upstream=target_up,
                    linked_services=[],
                    alerts=[alert],
                    reason=(
                        f"collapsed alerts within {window_seconds}s sharing upstream {target_up}"
                        if target_up
                        else f"single alert group for {alert.service}"
                    ),
                )
            )
    return groups

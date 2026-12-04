"""Track 1 periodic tasks: source health (R7) now; alert evaluation (R13) in Prompt 4."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from adapters.telemetry.live import probe
from core.collect.source_status import SourceMonitor
from core.events import make_event

HANDLERS: dict[str, Callable[..., Any]] = {}

_monitor: SourceMonitor | None = None
_last: dict[str, float] = {}


def monitor_for(app: Any) -> SourceMonitor:
    global _monitor
    c = app.config.slo.collect
    if _monitor is None or (_monitor.degraded_after, _monitor.down_after) != (
        c.degraded_after_failures,
        c.down_after_failures,
    ):
        _monitor = SourceMonitor(c.degraded_after_failures, c.down_after_failures)
    return _monitor


def probe_targets(app: Any) -> dict[str, str]:
    """What to probe: each live telemetry adapter's backend, and the Collector when any of them is live (or when asked to)."""
    ep, ch = app.config.adapters.endpoints, app.choices
    t: dict[str, str] = {}
    if ch.get("metrics") != "fixture":
        t["metrics"] = ep["prometheus"].rstrip("/") + "/-/ready"
    if ch.get("logs") != "fixture":
        t["logs"] = ep["loki"].rstrip("/") + "/ready"
    if ch.get("traces") != "fixture":
        t["traces"] = ep["tempo"].rstrip("/") + "/ready"
    if t or os.environ.get("DUIPATA_PROBE_COLLECTOR") == "1":
        host = urlparse(ep.get("collector_otlp", "http://otel-collector:4317")).hostname or "otel-collector"
        t["collector"] = f"http://{host}:13133/"
    return t


def source_health(
    app: Any, probe_fn: Callable[[str], tuple[bool, str]] = probe, now: datetime | None = None
) -> list[str]:
    """One polling round. Returns the names whose status changed (each also appends source_status_changed)."""
    gate = app.config.slo.collect.poll_seconds
    if now is None and time.monotonic() - _last.get("t", -1e9) < gate:
        return []
    _last["t"] = time.monotonic()
    store, mon = app.ports.audit_store, monitor_for(app)
    now = now or datetime.now(UTC)
    changed: list[str] = []
    for name, url in probe_targets(app).items():
        ok, detail = probe_fn(url)
        ch = mon.observe(name, ok, now, detail)
        st = mon.state(name)
        store.platform_state_set(
            f"source_status:{name}",
            {
                "status": st.status,
                "since": st.since.isoformat() if st.since else None,
                "detail": detail,
                "label": mon.label(name),
            },
        )
        if ch:
            ev = make_event(
                "source_status_changed",
                "platform",
                {
                    "source": name,
                    "before": ch.before,
                    "after": ch.after,
                    "detail": detail,
                    "run_id": None,
                    "note": f"{name}: {ch.before} -> {ch.after}",
                },
                config_snapshot_id=app.config.snapshot_id,
                decision_source="rule_decided",
            )
            store.append("platform", [ev], expected_seq=store.last_seq("platform"))
            changed.append(name)
    return changed


_cursor = {"revert_id": 0.0, "alerts": -1e9}


def alerts_and_metrics(app: Any) -> None:
    """Every `alerts.evaluate_every_s`: the three 14B alerts and the dead-man's switch, the self-observation gauges and this worker's own numbers."""
    from api import health_checks
    from observability import metrics

    store = app.ports.audit_store
    st = store.outbox_stats()
    metrics.OUTBOX_DEPTH.set(st.depth)
    metrics.OUTBOX_OLDEST.set(st.oldest_age_s or 0)
    seen = {e.ts.timestamp() for e in store.read_type("self_heal_reverted", 200)}
    new = [t for t in seen if t > _cursor["revert_id"]]
    if new:
        metrics.SELF_HEAL_REVERTS.inc(len(new))
        _cursor["revert_id"] = max(new)
    if time.monotonic() - _cursor["alerts"] < app.config.slo.alerts.evaluate_every_s:
        return
    _cursor["alerts"] = time.monotonic()
    health_checks.evaluate_alerts(app)
    health_checks.check_blind(app)
    health_checks.flush_own_stats(store, os.environ.get("DUIPATA_INSTANCE", "worker"))


PERIODIC: dict[str, tuple[float, Callable[..., Any]]] = {
    "source_health": (1.0, source_health),
    "alerts_and_metrics": (1.0, alerts_and_metrics),
}

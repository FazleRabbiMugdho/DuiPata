"""Refreshes the gauges that are read from the store, on every scrape. Imported lazily by /metrics."""

from __future__ import annotations

import time
from datetime import UTC, datetime

from . import metrics


def refresh() -> None:
    import wiring
    from api import t1_service

    app = wiring.get_app()
    store = app.ports.audit_store
    st = store.outbox_stats()
    metrics.OUTBOX_DEPTH.set(st.depth)
    metrics.OUTBOX_OLDEST.set(st.oldest_age_s or 0)
    hb = store.platform_state_get("worker_heartbeat")
    if hb and hb.get("ts"):
        metrics.WORKER_HEARTBEAT.set(datetime.fromisoformat(hb["ts"]).timestamp())
    rid = t1_service.latest_run(store)
    if rid:
        obs, cfg = t1_service.compute_cached(app, rid)
        metrics.set_burn(obs.sli.service, obs.sli.windows)
    _ = (time, UTC)

"""Track 1 platform health and alerts (R13, 14B): the service layer behind GET /platform/health and GET /alerts."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

import wiring
from api import t1_service
from core.events import make_event
from core.models.platform import AlertStatus, HealthSnapshot, SourceStatus
from core.observe import alerts as al
from core.observe.alerts import Inputs
from observability import metrics

METHOD = "p50/p95 of DuiPata's own API requests, measured in the API process over its last 2,000 requests (rolling), merged across instances weighted by request count; route-agnostic; concurrency 1 per client; see infra/measure_latency.sh for the scripted run"


def _now() -> datetime:
    return datetime.now(UTC)


def page_factor(cfg: Any) -> float:
    return max((t.factor for t in cfg.slo.burn_rate_ladder if t.action == "page"), default=14.4)


def flush_own_stats(store: Any, instance: str) -> None:
    store.platform_state_set(
        f"own_stats:{instance}",
        {
            **metrics.OWN.summary(),
            "seen": _now().isoformat(),
            "since": datetime.fromtimestamp(metrics.OWN.started, UTC).isoformat(),
        },
    )


def own_summary(store: Any) -> dict[str, Any]:
    rows = {k.removeprefix("own_stats:"): v for k, v in store.platform_state_prefix("own_stats:").items()}
    n = sum(r["requests"] for r in rows.values())
    err = sum(r["errors_5xx"] for r in rows.values())

    def merged(key: str) -> float | None:
        have = [(r[key], r["requests"]) for r in rows.values() if r.get(key) is not None and r["requests"]]
        return round(sum(v * w for v, w in have) / sum(w for _, w in have), 2) if have else None

    return {
        "requests": n,
        "errors_5xx": err,
        "p50_ms": merged("p50_ms"),
        "p95_ms": merged("p95_ms"),
        "p99_ms": merged("p99_ms"),
        "method": METHOD,
        "instances": [
            {"instance": k, "seen": v.get("seen"), "requests": v["requests"], "p95_ms": v.get("p95_ms")}
            for k, v in sorted(rows.items())
        ],
    }


def alert_inputs(app: wiring.App) -> Inputs:
    store, cfg = app.ports.audit_store, t1_service.active_config(app)
    burn5 = burn1 = None
    ev: dict[str, list[str]] = {}
    rid = t1_service.latest_run(store)
    if rid:
        try:
            obs, _ = t1_service.compute_cached(app, rid)
            by = {w.window: w.burn for w in obs.sli.windows}
            burn5, burn1 = by.get("5m"), by.get("1h")
            ev[al.BURN] = [f"run:{rid}", f"config:{cfg.snapshot_id}"]
        except Exception:  # noqa: BLE001  (no data is not an alert)
            pass
    hb = store.platform_state_get("worker_heartbeat")
    age = (_now() - datetime.fromisoformat(hb["ts"])).total_seconds() if hb and hb.get("ts") else None
    qage = store.outbox_stats().oldest_age_s
    win = timedelta(seconds=cfg.slo.alerts.self_heal_window_s)
    reverts = [e for e in store.read_type("self_heal_reverted", 200) if _now() - e.ts <= win]
    ev[al.REVERT] = [f"{e.stream_id}#{e.type}" for e in reverts[:5]]
    ev[al.STALLED] = ["platform_state:worker_heartbeat", "outbox"]
    return Inputs(
        burn_5m=burn5,
        burn_1h=burn1,
        heartbeat_age_s=age,
        queue_age_s=qage,
        reverts_in_window=len(reverts),
        evidence=ev,
    )


def evaluate_alerts(app: wiring.App, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Evaluate, persist, and append alert_fired / alert_cleared exactly once per episode, even with two evaluators (api1, api2, worker)."""
    store, cfg = app.ports.audit_store, t1_service.active_config(app)
    now = now or _now()
    pf = page_factor(cfg)
    prev = {a: store.platform_state_get(f"alert:{a}") or {} for a in al.definitions(cfg.slo.alerts, pf)}
    inputs = alert_inputs(app)
    state, transitions = al.evaluate(inputs, {k: v for k, v in prev.items() if v}, now, cfg.slo.alerts, pf)
    defs = al.definitions(cfg.slo.alerts, pf)
    for t in transitions:
        if not store.idempotency_put(f"alert:{t.key}", "t", 200, {}, "platform"):
            continue  # the other evaluator already wrote this transition
        d = defs[t.alert]
        payload = {
            "alert": t.alert,
            "condition": d.condition,
            "value": t.value,
            "window": d.window,
            "evidence_ids": inputs.evidence.get(t.alert, []),
            "run_id": None,
            "note": f"{t.alert} {t.kind}",
        }
        if t.kind == "cleared":
            payload["cleared_by"] = d.recovery
        ev = make_event(
            "alert_fired" if t.kind == "fired" else "alert_cleared",
            "platform",
            payload,
            config_snapshot_id=cfg.snapshot_id,
            decision_source="rule_decided",
        )
        for _ in range(3):
            try:
                store.append("platform", [ev], expected_seq=store.last_seq("platform"))
                break
            except Exception:  # noqa: BLE001  (a concurrent append: take the new head and retry)
                continue
    for aid, st in state.items():
        store.platform_state_set(f"alert:{aid}", st)
    return state


def check_blind(app: wiring.App) -> dict[str, Any] | None:
    """Dead-man's switch: Prometheus must see DuiPataWatchdog. Absent, or Prometheus unreachable, means monitoring is blind."""
    store = app.ports.audit_store
    if os.environ.get("DUIPATA_EXPECT_PROMETHEUS", "0") != "1":
        return store.platform_state_get("monitoring_blind")
    base = app.config.adapters.endpoints["prometheus"].rstrip("/")
    ok, why = False, "Prometheus unreachable"
    try:
        r = httpx.get(
            f"{base}/api/v1/query", params={"query": 'ALERTS{alertname="DuiPataWatchdog"}'}, timeout=2
        )
        ok = bool(r.json()["data"]["result"])
        why = "" if ok else "Prometheus is up but the DuiPataWatchdog alert is absent"
    except (httpx.HTTPError, KeyError, ValueError):
        pass
    cur = store.platform_state_get("monitoring_blind")
    if ok and cur:
        store.platform_state_set("monitoring_blind", None)
        return None
    if not ok and not cur:
        cur = {"since": _now().isoformat(), "reason": why}
        store.platform_state_set("monitoring_blind", cur)
    return cur if not ok else None


def alerts_view(app: wiring.App) -> list[AlertStatus]:
    cfg = t1_service.active_config(app)
    defs = al.definitions(cfg.slo.alerts, page_factor(cfg))
    state = evaluate_alerts(app)
    out = []
    for aid, d in defs.items():
        st = state.get(aid, {})
        out.append(
            AlertStatus(
                id=aid,
                name=d.name,
                state=st.get("state", "ok"),
                severity=d.severity,
                condition=d.condition,
                recovery=d.recovery,
                window=d.window,
                last_fired=st.get("fired_at"),
                last_cleared=st.get("cleared_at"),
                value=st.get("value"),
                evidence=[f"query:{aid}"],
            )
        )
    return out


def health(app: wiring.App) -> HealthSnapshot:
    store, cfg = app.ports.audit_store, t1_service.active_config(app)
    alerts = alerts_view(app)
    services: list[dict[str, Any]] = []
    per_burn: dict[str, float] = {}
    excluded: dict[str, int] = {}
    budget_left = None
    rid = t1_service.latest_run(store)
    rate = None
    if rid:
        try:
            obs, _ = t1_service.compute_cached(app, rid)
            s = obs.sli
            meta = t1_service.run_meta(store, rid)
            minutes = max(meta["data_seconds"] / 60, 1)
            rate = round((s.total + sum(e.removed for e in s.exclusions)) / minutes, 1)
            per_burn[s.service] = s.single_window_burn
            excluded = {e.rule_id: e.removed for e in s.exclusions}
            budget_left = s.budget.remaining
            services.append(
                {
                    "service": s.service,
                    "run_id": rid,
                    "request_rate_per_min": rate,
                    "user_visible_error_rate": s.error_rate,
                    "budget_remaining": s.budget.remaining,
                    "burn": {w.window: w.burn for w in s.windows},
                    "excluded_by_rule": excluded,
                    "evidence_label": s.evidence_label,
                }
            )
        except Exception:  # noqa: BLE001
            pass
    hb = store.platform_state_get("worker_heartbeat") or {}
    age = (_now() - datetime.fromisoformat(hb["ts"])).total_seconds() if hb.get("ts") else None
    st = store.outbox_stats()
    acts = {
        t: len(store.read_type(t, 1000)) for t in ("action_executed", "action_refused", "action_replayed")
    }
    worker = {
        "instance": hb.get("instance"),
        "heartbeat_age_s": None if age is None else round(age, 1),
        "queue_depth": st.depth,
        "oldest_age_s": st.oldest_age_s,
        "done": st.done,
        "failed": st.failed,
        "dead": st.dead,
        "actions": acts,
    }
    own = own_summary(store)
    ob = cfg.slo.alerts.own_slo_objective
    own_slo = (1 - own["errors_5xx"] / own["requests"]) if own["requests"] else None
    breaker = getattr(app.ports.reasoning, "breaker", None)
    raw_reasoning = getattr(
        getattr(app.ports.reasoning, "_port", app.ports.reasoning), "_port", app.ports.reasoning
    )
    llm_status = raw_reasoning.status() if callable(getattr(raw_reasoning, "status", None)) else {}
    llm = {
        "adapter": app.choices.get("reasoning"),
        "breaker": getattr(breaker, "state", "closed"),
        "fallback": cfg.agent.reasoning.circuit_breaker.fallback,
        **llm_status,
    }
    from api.t1_service import sources

    return HealthSnapshot(
        request_rate_per_min=rate,
        latency_p95_ms=own["p95_ms"],
        own_slo=own_slo,
        per_service_burn=per_burn,
        budget_remaining=budget_left,
        excluded_by_rule=excluded,
        sources=[SourceStatus.model_validate(x.model_dump()) for x in sources(app)],
        alerts=alerts,
        sample=False,
        services=services,
        worker=worker,
        own={**own, "objective": ob, "slo_met": None if own_slo is None else own_slo >= ob},
        llm=llm,
        monitoring_blind=check_blind(app),
        instances_seen=own["instances"],
    )

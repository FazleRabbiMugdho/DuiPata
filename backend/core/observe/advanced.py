"""Part II Observe (R8): the same Observed result as Part I, computed from 72 h of cumulative counters."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.models.errors import ReadOnlyMode
from core.models.slo import BudgetStatus, SliResult
from core.ports.types import FixtureQuery

from . import advanced_sli as adv
from .detect import Detection
from .durations import parse_duration
from .ladder import ASSUMPTION_NOTE, burn_of, window_names


def _subject(s: adv.Subject, min_events: int) -> dict[str, Any]:
    return {
        "name": s.name,
        "breach": s.breach,
        "low_traffic": s.low_traffic,
        "text": s.describe(min_events),
        "fired_tiers": [t.tier for t in s.tiers if t.fired],
        "windows": [w.model_dump(mode="json") for w in s.windows],
    }


def _fast_burn(lat: adv.Latency, factor: float) -> tuple[str, float, float] | None:
    """Latency is degraded NOW: the two shortest windows both burn at the page factor. The long window may not have caught up."""
    two = sorted(lat.windows, key=lambda w: parse_duration(w.window))[:2]
    if len(two) == 2 and all(not w.no_data and w.burn >= factor for w in two):
        return f"{two[0].window}/{two[1].window}", min(w.burn for w in two), two[0].error_rate
    return None


def detect_advanced(
    sli: SliResult, lat: adv.Latency | None, merchants: list[adv.Subject], page_factor: float = 14.4
) -> Detection | None:
    fired = [t for t in sli.tiers if t.fired]
    pages = [t for t in fired if t.action == "page"]
    if pages:
        t = max(pages, key=lambda x: x.factor)
        return Detection("SEV-1", f"burn {t.long_burn:g}× ≥ {t.factor:g}× on {t.long}/{t.short}")
    if fired:
        t = max(fired, key=lambda x: x.factor)
        return Detection(
            "SEV-3",
            f"below page threshold; ticket (burn {t.long_burn:g}× ≥ {t.factor:g}× on {t.long}/{t.short})",
        )
    if lat and lat.windows:
        fast = _fast_burn(lat, page_factor)
        if fast is not None:
            return Detection(
                "SEV-2",
                f"latency SLI fast burn {fast[1]:g}× on {fast[0]}: {fast[2]:.0%} of requests slower than {lat.threshold_ms} ms while availability is inside its objective",
                "latency",
            )
    for m in merchants:
        if m.breach:
            return Detection(
                "SEV-2",
                f"merchant {m.name} breaches its SLI ({m.describe(0)}) inside an aggregate that is healthy",
                f"merchant:{m.name}",
            )
    return None


def _spark(series, name, callees, lat, tiers, step, obj, svc):  # type: ignore[no-untyped-def]
    """Rolling burn lines for the S3 sparkline: the shortest window, 1 h and 6 h where the ladder has them."""
    names = [w for w in window_names(tiers) if w in ("5m", "1h", "6h")]
    g = adv.edge_groups(series, name, callees)
    out: dict = {
        "availability": {
            w: adv.spark(g["errors"], g["total"], adv.points_for(parse_duration(w), step), obj, marks=series)
            for w in names
        }
    }
    if lat is not None and lat.bucket and svc.latency_sli:
        le = [s for s in series if s.name == adv.BUCKET and s.labels.get("destination_service") == name]
        total = [s for s in le if s.labels.get("le") == "+Inf"]
        bad = adv.bad_series([s for s in le if s.labels.get("le") == lat.bucket], total)
        out["latency"] = {
            w: adv.spark(
                bad, total, adv.points_for(parse_duration(w), step), svc.latency_sli.objective, marks=series
            )
            for w in names
        }
    return out


def observe_advanced_run(
    *,
    store: Any,
    metrics: Any,
    cfg: ConfigBundle,
    run_id: str,
    meta: dict[str, Any],
    history: str | None = None,
    objective: float | None = None,
    budgeting: str | None = None,
):  # noqa: ANN201
    from .stage import Observed, edge_service

    start, end = datetime.fromisoformat(meta["window_start"]), datetime.fromisoformat(meta["window_end"])
    series: list[Any] = []
    queries: list[str] = []
    try:
        for name_ in (
            adv.REQ,
            adv.BUCKET,
            adv.MERCHANT,
        ):  # by name: the same calls work against a fixture or a live Prometheus
            res = metrics.query(
                FixtureQuery(kind="counter", filters={"run_id": run_id, "name": name_}), start, end
            )
            series += res.series
            queries.append(res.query)
    except Exception as exc:  # noqa: BLE001
        raise ReadOnlyMode("telemetry unavailable: the counter source failed", reason=str(exc)[:200]) from exc
    name, svc = edge_service(cfg)
    step = int(meta.get("step_seconds") or 60)
    tiers = cfg.slo.burn_rate_ladder
    obj = objective if objective is not None else svc.objective
    ctx = meta.get("context") or {}
    callees = adv.callees_of(ctx.get("edge_path"), name)
    windows, tier_res = adv.availability(series, name, callees, tiers, step, obj)
    longest = max(windows, key=lambda w: parse_duration(w.window))
    shortest = min(windows, key=lambda w: parse_duration(w.window))
    method = budgeting or svc.budgeting_method
    g = adv.edge_groups(series, name, callees)
    err_rate = longest.error_rate
    if method == "timeslices":
        n = adv.points_for(parse_duration(longest.window), step)
        err_rate = 1.0 - adv.timeslice_sli(g["errors"], g["total"], n, svc.timeslice_good_threshold)
    total = longest.total or 0
    per_sec = total / parse_duration(longest.window) if total else 0.0
    budget_total = per_sec * svc.window_days * 86_400 * (1 - obj)
    consumed = float(round(err_rate * total))
    sli = SliResult(
        service=name,
        reading=cfg.slo.reading_default,
        history_assumption=history or cfg.slo.history_assumption,  # type: ignore[arg-type]
        good=int(total - consumed),
        total=int(total),
        sli=round(1 - err_rate, 6),
        error_rate=round(err_rate, 6),
        exclusions=[],
        sli_without={},
        single_window_burn=shortest.burn,
        windows=windows,
        tiers=tier_res,
        budget=BudgetStatus(
            total=round(budget_total, 2),
            consumed=consumed,
            remaining=round(budget_total - consumed, 2),
            consumed_pct=round(consumed / budget_total * 100, 2) if budget_total else 0.0,
        ),
        served_by="primary",
        path_agreement=True,
        assumption_note=f"{adv.JOIN_NOTE} {ASSUMPTION_NOTE['sustained'] if False else ''}".strip(),
        config_snapshot_id=cfg.snapshot_id,
        evidence_label="measured",
    )
    gaps = [
        {
            "kind": "scrape_gap",
            "what": f"{s.id} ({s.name}) has missing scrape points",
            "why": "no-data, never counted as zero",
        }
        for s in series
        if any(p.value is None for p in s.points)
    ]
    lat = None
    if svc.latency_sli and svc.latency_sli.enabled:
        lat = adv.latency(series, name, svc.latency_sli.threshold_ms, tiers, step, svc.latency_sli.objective)
        if lat.gap:
            gaps.append({"kind": "signal_absent", "what": lat.gap, "why": "histogram bucket missing"})
    mer = (
        adv.merchants(
            series,
            svc.merchant_sli.label,
            tiers,
            step,
            svc.merchant_sli.objective,
            svc.merchant_sli.min_events,
        )
        if svc.merchant_sli and svc.merchant_sli.enabled
        else []
    )
    rts = adv.routes(series, name, tiers, step, obj, svc.min_events_for_paging)
    page_factor = max((t.factor for t in tiers if t.action == "page"), default=14.4)
    det = detect_advanced(sli, lat, mer, page_factor)
    obs = Observed(sli, [], [], det, gaps, queries)
    obs.extras = {
        "kind": "advanced",
        "join_note": adv.JOIN_NOTE,
        "budgeting": method,
        "windows_evaluated": window_names(tiers),
        "spark": _spark(series, name, callees, lat, tiers, step, obj, svc),
        "latency": None
        if lat is None
        else {
            "fast_burn": _fast_burn(lat, page_factor) is not None,
            "threshold_ms": lat.threshold_ms,
            "bucket_le": lat.bucket,
            "gap": lat.gap,
            "windows": [w.model_dump(mode="json") for w in lat.windows],
            "tiers": [t.model_dump(mode="json") for t in lat.tiers],
        },
        "merchants": [_subject(m, svc.merchant_sli.min_events if svc.merchant_sli else 0) for m in mer],
        "routes": [_subject(r, svc.min_events_for_paging) for r in rts],
    }
    return obs


__all__ = ["burn_of", "detect_advanced", "observe_advanced_run"]

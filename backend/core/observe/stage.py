"""Observe stage (R1, R8): the edge SLI from stored rows, a second path from metrics, and incident detection.

Recomputes from stored rows only. It never re-ingests, so changing the objective in config is a cheap recompute.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.events import incident_stream, make_event
from core.models.errors import ReadOnlyMode
from core.models.ids import new_incident_id
from core.models.slo import SliResult
from core.pipeline import ChainEnded, PipelineContext, StageResult
from core.ports.types import FixtureQuery

from . import metric_path, request_path
from .detect import Detection, detect
from .exclusions import RuleCounts, build_rules, count_buckets
from .slo import compute_sli


class ObserveError(RuntimeError):
    pass


def edge_service(cfg: ConfigBundle) -> tuple[str, Any]:
    for name, s in cfg.slo.services.items():
        if s.edge_path:
            return name, s
    raise ObserveError("no service with edge_path: true in config/slo.yaml")


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def not_ready_pods(metrics: Any, run_id: str, start: datetime, end: datetime) -> list[str]:
    try:
        res = metrics.query(
            FixtureQuery(kind="metric", filters={"run_id": run_id, "name": "kube_pod_status_ready"}),
            start,
            end,
        )
    except Exception:  # noqa: BLE001  (a missing signal is a gap, not a failure)
        return []
    return [s.labels.get("pod", "?") for s in res.series if s.points and s.points[-1].value == 0]


class Observed:
    """The result of one Observe computation, reusable by the API for on-demand recompute."""

    def __init__(
        self,
        sli: SliResult,
        buckets: list,
        rules: list,
        detection: Detection | None,
        gaps: list[dict[str, str]],
        queries: list[str],
    ) -> None:
        self.sli, self.buckets, self.rules, self.detection, self.gaps, self.queries = (
            sli,
            buckets,
            rules,
            detection,
            gaps,
            queries,
        )
        self.extras: dict[str, Any] = {}  # Part II findings: latency, merchants, routes


def observe_run(
    *,
    store: Any,
    metrics: Any,
    cfg: ConfigBundle,
    run_id: str,
    reading: str | None = None,
    history: str | None = None,
    objective: float | None = None,
    budgeting: str | None = None,
    metrics_fail_ok: bool = True,
) -> Observed:
    meta = store.platform_state_get(f"run_meta:{run_id}")
    if not meta:
        raise ObserveError(f"run {run_id} has no collected data")
    if meta.get("kind") in ("advanced", "variant"):
        from .advanced import observe_advanced_run

        return observe_advanced_run(
            store=store,
            metrics=metrics,
            cfg=cfg,
            run_id=run_id,
            meta=meta,
            history=history,
            objective=objective,
            budgeting=budgeting,
        )
    name, svc = edge_service(cfg)
    rules = build_rules(cfg.slo.exclusions)
    start, end = _dt(meta["window_start"]), _dt(meta["window_end"])
    data_seconds = int(meta["data_seconds"])
    history = history or cfg.slo.history_assumption
    reading = reading or meta.get("reading") or cfg.slo.reading_default
    gaps: list[dict[str, str]] = []
    queries: list[str] = []

    req_counts: RuleCounts | None = None
    buckets: list = []
    try:
        buckets = request_path.load_buckets(store, run_id)
        if buckets:
            req_counts = count_buckets(buckets, rules)
    except ReadOnlyMode:
        raise
    except Exception as exc:  # noqa: BLE001  (preferred path failed: try the backup)
        gaps.append(
            {"kind": "path_failed", "what": "request path unavailable", "why": f"{type(exc).__name__}: {exc}"}
        )

    met: metric_path.MetricPathResult | None = None
    try:
        met = metric_path.compute_counts(
            metrics, run_id, name, svc.measured_at or "gateway-edge", rules, start, end
        )
    except Exception as exc:  # noqa: BLE001
        gaps.append(
            {"kind": "path_failed", "what": "metric path unavailable", "why": f"{type(exc).__name__}: {exc}"}
        )

    if req_counts is None and met is None:
        raise ReadOnlyMode("telemetry unavailable on both paths", gaps=gaps)

    used, served = (
        (req_counts, "primary") if req_counts is not None else (met.counts if met else None, "backup")
    )
    assert used is not None
    if met:
        queries += met.queries
        gaps += [{"kind": "metric_path_note", "what": n, "why": "metric path"} for n in met.notes]

    minutes = None
    if (objective is None and svc.budgeting_method == "timeslices") or budgeting == "timeslices":
        minutes = request_path.minute_slices(buckets, lambda b: not any(r.matches(b) for r in rules))
    cn, ce = (
        sum(b.count for b in buckets if b.is_canary),
        sum(b.count for b in buckets if b.is_canary and b.error),
    )
    args = dict(
        service_name=name,
        service=svc,
        exclusion_specs=cfg.slo.exclusions,
        tiers=cfg.slo.burn_rate_ladder,
        data_seconds=data_seconds,
        snapshot_id=cfg.snapshot_id,
        reading=reading,
        history_assumption=history,
        objective_override=objective,
        method_override=budgeting,
        minutes=minutes,
        canary_error_rate=(ce / cn if cn else None),
    )
    sli = compute_sli(counts=used, served_by=served, **args)
    if served == "backup":  # the request path had nothing: the metric path answers alone and is labelled so
        sli = sli.model_copy(update={"metric_path_sli": sli.sli, "path_agreement": False})

    if met and req_counts is not None:
        other = compute_sli(counts=met.counts, served_by="backup", **args)
        ok, diff = metric_path.agree(sli.sli, other.sli, cfg.slo.dual_path_tolerance_pp)
        sli = sli.model_copy(
            update={
                "path_agreement": ok,
                "request_path_sli": sli.sli,
                "metric_path_sli": other.sli,
                "path_diff_pp": diff,
            }
        )
        if not ok:
            gaps.append(
                {
                    "kind": "paths_disagree",
                    "what": f"request path and metric path disagree by {diff} pp",
                    "why": "an exclusion or a series differs between the two paths",
                }
            )
    elif met is None and req_counts is not None:
        sli = sli.model_copy(update={"path_agreement": False, "request_path_sli": sli.sli})
        gaps.append(
            {
                "kind": "backup_unavailable",
                "what": "metric path unavailable",
                "why": "served by the request path alone",
            }
        )

    det = detect(
        sli,
        objective=objective if objective is not None else svc.objective,
        buckets=buckets,
        rules=rules,
        not_ready_pods=not_ready_pods(metrics, run_id, start, end),
        min_events=svc.min_events_for_paging,
    )
    return Observed(sli, buckets, rules, det, gaps, queries)


class ObserveStage:
    name = "observe"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        store = ctx.ports.audit_store
        cfg: ConfigBundle = ctx.config
        try:
            obs = observe_run(store=store, metrics=ctx.ports.metrics, cfg=cfg, run_id=ctx.run_id)
        except ReadOnlyMode as exc:
            ev = make_event(
                "source_status_changed",
                f"run:{ctx.run_id}",
                {"run_id": ctx.run_id, "source": "telemetry", "status": "DOWN", "note": str(exc)},
                config_snapshot_id=ctx.config_snapshot_id,
            )
            return ChainEnded(self.name, "telemetry unavailable on both paths; read-only", [ev])
        except ObserveError as exc:
            return ChainEnded(self.name, str(exc))

        name, _ = edge_service(cfg)
        sli_dump = obs.sli.model_dump(mode="json")
        # Include top-level SliResult keys alongside nested `sli` so both projections and acceptance checks read cleanly.
        tiers_out = list(sli_dump.get("tiers") or [])
        lat_info = obs.extras.get("latency") if obs.extras else None
        if (
            isinstance(lat_info, dict)
            and lat_info.get("fast_burn")
            and not any(t.get("fired") for t in tiers_out)
        ):
            tiers_out = [
                {**t, "tier": "latency", "kind": "latency"}
                for t in (lat_info.get("tiers") or [])
                if t.get("fired")
            ] or [{"tier": "latency", "kind": "latency", "fired": True}]
        payload = {
            **sli_dump,
            "tiers": tiers_out,
            "run_id": ctx.run_id,
            "service": name,
            "sli": sli_dump,
            "gaps": obs.gaps,
            "queries": obs.queries,
            "advanced": obs.extras or None,
            "note": f"SLI {obs.sli.sli:.4%}, burn {obs.sli.single_window_burn:g}×",
        }
        if obs.detection is None:
            ev = make_event(
                "indicator_computed",
                f"run:{ctx.run_id}",
                payload,
                config_snapshot_id=ctx.config_snapshot_id,
                decision_source="rule_decided",
            )
            return ChainEnded(self.name, "nothing user-visible is burning", [ev])
        iid = new_incident_id()
        meta = ctx.ports.audit_store.platform_state_get(f"run_meta:{ctx.run_id}") or {}
        stream = incident_stream(iid)
        det = make_event(
            "incident_detected",
            stream,
            {
                "incident_id": iid,
                "run_id": ctx.run_id,
                "scenario": meta.get("scenario"),
                "service": name,
                "summary": f"{name} user-visible error rate {obs.sli.error_rate:.2%}, burn {obs.sli.single_window_burn:g}×",
                "severity": obs.detection.severity,
                "severity_reason": obs.detection.reason,
                "subset": obs.detection.subset,
                "autonomy_level": cfg.agent.autonomy.default,
                "note": obs.detection.reason,
            },
            config_snapshot_id=ctx.config_snapshot_id,
            decision_source="rule_decided",
        )
        ind = make_event(
            "indicator_computed",
            stream,
            {**payload, "incident_id": iid},
            config_snapshot_id=ctx.config_snapshot_id,
            decision_source="rule_decided",
        )
        extra_scratch: dict[str, Any] = {
            "incident_id": iid,
            "state": "DETECTED",
            "sli": obs.sli,
            "sli_result": obs.sli,
            "severity": obs.detection.severity,
        }
        if meta:
            extra_scratch.setdefault("context", ctx.scratch.get("context") or meta.get("context") or {})
            extra_scratch.setdefault(
                "scenario_context", ctx.scratch.get("scenario_context") or meta.get("context") or {}
            )
            if not ctx.scratch.get("window_start") and meta.get("window_start"):
                extra_scratch["window_start"] = _dt(meta["window_start"])
            if not ctx.scratch.get("window_end") and meta.get("window_end"):
                extra_scratch["window_end"] = _dt(meta["window_end"])
        if obs.extras:
            breached_merchants = [m["name"] for m in obs.extras.get("merchants", []) if m.get("breach")]
            if breached_merchants:
                extra_scratch["affected_merchants"] = breached_merchants
            breached_routes = [r["name"] for r in obs.extras.get("routes", []) if r.get("breach")]
            if breached_routes:
                extra_scratch["affected_routes"] = breached_routes
        return StageResult(events=[det, ind], scratch=extra_scratch)


STAGE = ObserveStage()

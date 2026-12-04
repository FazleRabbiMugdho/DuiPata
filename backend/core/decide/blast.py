"""Blast radius computation (R3): strictly along the user-visible edge path, never widening to off-path services."""

from __future__ import annotations

from typing import Any

from core.config import ConfigBundle
from core.models.attribution import Attribution
from core.models.decide import BlastRadius
from core.models.evidence import EvidenceSet
from core.models.slo import SliResult
from core.models.telemetry import RequestObservation


def edge_path_set(context: dict[str, Any], cfg: ConfigBundle) -> list[str]:
    ep = context.get("edge_path")
    out: list[str] = []
    if isinstance(ep, list):
        for item in ep:
            if isinstance(item, str) and item not in out:
                out.append(item)
            elif isinstance(item, list):
                for x in item:
                    if str(x) not in out:
                        out.append(str(x))
    if not out:
        out = [svc for svc, s in cfg.slo.services.items() if s.edge_path]
        if "gateway-edge" not in out:
            out.insert(0, "gateway-edge")
    return out


def compute_blast_radius(
    *,
    sli: SliResult | None,
    attribution: Attribution | None,
    evidence: EvidenceSet,
    requests: list[RequestObservation],
    context: dict[str, Any],
    cfg: ConfigBundle,
    internal_error_rate: float | None = None,
    amplification: float | None = None,
    affected_merchants: list[str] | None = None,
    affected_routes: list[str] | None = None,
) -> BlastRadius:
    """Compute affected edge-path services, routes, merchants, and user-visible vs internal error split."""
    edge_svcs = set(edge_path_set(context, cfg))
    services: list[str] = []

    def _add_svc(name: str | None) -> None:
        if name and name in edge_svcs and name not in services:
            services.append(name)

    if sli is not None and sli.service in edge_svcs:
        _add_svc(sli.service)

    # Pod crash (Scenario E): confined to that service replica only
    if attribution is not None and attribution.mechanism == "pod_crash":
        _add_svc(
            attribution.object_name
            if attribution.object_name in edge_svcs
            else (sli.service if sli else "payments-api")
        )
        routes = list(affected_routes or [])
        if not routes:
            for sp in evidence.spans:
                r = sp.attributes.get("http.route")
                if sp.status == "ERROR" and r and r not in routes:
                    routes.append(str(r))
        return BlastRadius(
            services=services or ["payments-api"],
            routes=routes,
            merchants=list(affected_merchants or []),
            user_visible_requests=sli.total if sli else 0,
            user_visible_error_rate=sli.error_rate if sli else 0.0,
            internal_error_rate=internal_error_rate
            if internal_error_rate is not None
            else (sli.error_rate if sli else 0.0),
            amplification=amplification,
        )

    # Normal edge-path attribution: include caller + constrained upstream on edge path
    for sp in evidence.spans:
        if sp.status == "ERROR":
            _add_svc(sp.service)
            _add_svc(sp.attributes.get("server.address"))
    if attribution is not None and attribution.object_name in edge_svcs:
        _add_svc(attribution.object_name)

    routes = list(affected_routes or [])
    if not routes:
        for req in requests:
            if (
                req.outcome == "error"
                and not req.is_canary
                and not req.mesh_rejected
                and req.route not in routes
            ):
                routes.append(req.route)
        for sp in evidence.spans:
            r = sp.attributes.get("http.route")
            if sp.status == "ERROR" and r and str(r) not in routes:
                routes.append(str(r))

    merchants = list(affected_merchants or [])
    if not merchants:
        for m in evidence.metrics:
            if m.name == "payments_requests_total" and m.labels.get("outcome") == "error":
                merch = m.labels.get("merchant")
                val = m.points[-1].value if m.points else 0
                if merch and val and val > 0 and merch not in merchants:
                    merchants.append(merch)

    uv_total = (
        sli.total
        if sli
        else len([r for r in requests if not r.is_canary and not r.mesh_rejected and r.attempt_number == 1])
    )
    uv_rate = sli.error_rate if sli else 0.0
    int_rate = internal_error_rate if internal_error_rate is not None else uv_rate

    return BlastRadius(
        services=services or (["payments-api"] if "payments-api" in edge_svcs else []),
        routes=routes,
        merchants=merchants,
        user_visible_requests=uv_total,
        user_visible_error_rate=round(uv_rate, 6),
        internal_error_rate=round(int_rate, 6),
        amplification=amplification,
    )

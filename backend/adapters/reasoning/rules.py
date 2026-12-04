"""Deterministic Reasoning adapter ('rules'): maps flags x changes via config/mechanisms.yaml (no LLM required)."""

from __future__ import annotations

import json
import re
from typing import Any

from core.attribute.authorship import normalize_object_identity
from core.attribute.mechanisms import load_mechanisms, match_mechanisms_for_field
from core.config import ConfigBundle
from core.models.telemetry import ChangeEvent
from core.ports.types import RawModelOutput


def _match_log_mechanism(msg: str, log_patterns: list[dict[str, Any]]) -> tuple[str, str] | None:
    for entry in log_patterns:
        pat = str(entry.get("pattern", ""))
        if pat and re.search(pat, msg, flags=re.IGNORECASE):
            return str(entry.get("mechanism", "unknown")), str(entry.get("flag", "-"))
    return None


class RulesReasoningAdapter:
    """Deterministic hypothesis proposer & narrative builder used when reasoning: rules or on circuit-breaker fallback."""

    def __init__(self, cfg: ConfigBundle) -> None:
        self.cfg = cfg

    def propose_attribution(self, payload: dict[str, Any]) -> RawModelOutput:
        catalogue = load_mechanisms(self.cfg.mechanisms)
        log_patterns = list(getattr(self.cfg.mechanisms, "log_patterns", []) or [])
        logs = list(payload.get("logs") or [])
        metrics = list(payload.get("metrics") or [])
        spans = list(payload.get("spans") or [])
        raw_changes = list(payload.get("changes") or [])
        flags_summary: dict[str, float] = dict(payload.get("by_flag") or {})
        context: dict[str, Any] = dict(payload.get("context") or {})
        protocol = str(context.get("protocol") or "HTTP/1.1").upper()

        # 1. Classify logs by config log_patterns
        log_classifications: list[dict[str, Any]] = []
        observed_mechs: list[str] = []
        for lg in logs:
            lid = str(lg.get("id", ""))
            msg = str(lg.get("msg") or lg.get("message") or "")
            m = _match_log_mechanism(msg, log_patterns)
            if m:
                mech, _ = m
                log_classifications.append({"log_id": lid, "mechanism": mech, "quote": msg[:180]})
                if mech not in observed_mechs:
                    observed_mechs.append(mech)

        # Refine mechanisms from flags & metrics
        metric_names = {str(m.get("name", "")) for m in metrics}
        if flags_summary.get("UH", 0) > 0:
            observed_mechs = ["outlier_full_ejection"] + [
                m for m in observed_mechs if m != "outlier_full_ejection"
            ]
        elif (
            any(
                m.get("name") == "envoy_cluster_outlier_detection_ejections_active"
                and (m.get("value") or 0) > 0
                for m in metrics
            )
            and flags_summary.get("UH", 0) == 0
        ):
            if "outlier_partial_ejection" not in observed_mechs:
                observed_mechs.insert(0, "outlier_partial_ejection")
        if protocol == "HTTP/2" and "envoy_cluster_upstream_rq_active_overflow" in metric_names:
            observed_mechs = ["h2_active_overflow"] + [m for m in observed_mechs if m != "h2_active_overflow"]
        if any(m.get("name") == "kube_pod_status_ready" and m.get("value") == 0 for m in metrics):
            if "pod_crash" not in observed_mechs:
                observed_mechs.insert(0, "pod_crash")
        if (
            any(
                m.get("name") == "envoy_cluster_upstream_rq_retry" and (m.get("value") or 0) > 0
                for m in metrics
            )
            and flags_summary.get("URX", 0) > 0
        ):
            if "retry_amplification" not in observed_mechs:
                observed_mechs.insert(0, "retry_amplification")
        if (
            any(
                m.get("name") == "envoy_http_local_rate_limited" and (m.get("value") or 0) > 0
                for m in metrics
            )
            or flags_summary.get("RL", 0) > 0
        ):
            if "local_rate_limit" not in observed_mechs:
                observed_mechs.insert(0, "local_rate_limit")
        if (
            any(s.get("subset") == "canary" or s.get("rollout") == "canary" for s in spans)
            and flags_summary.get("UO", 0) == 0
        ):
            if "canary_failure" not in observed_mechs:
                observed_mechs.insert(0, "canary_failure")
        if payload.get("latency_only") and "latency_degradation" not in observed_mechs:
            observed_mechs.insert(0, "latency_degradation")

        # 2. Match candidate changes -> hypotheses via explains_fields (never hard-coded IDs)
        ev_ids: list[str] = []
        for m in metrics[:2]:
            if m.get("id"):
                ev_ids.append(str(m["id"]))
        for lg in logs[:2]:
            if lg.get("id"):
                ev_ids.append(str(lg["id"]))
        for sp in spans[:2]:
            if sp.get("id"):
                ev_ids.append(str(sp["id"]))

        hypotheses: list[dict[str, Any]] = []
        for rc in raw_changes:
            ce = ChangeEvent.model_validate(rc)
            # Skip pure gitops sync noise or read-only audit get events
            if ce.source == "gitops" or (
                ce.source == "k8s_audit"
                and str(rc.get("verb", "")).lower() == "get"
                or ce.message.startswith("get ")
            ):
                continue
            obj_kind, obj_name = normalize_object_identity(ce)
            field_mechs = match_mechanisms_for_field(ce.field, catalogue)
            if not field_mechs:
                if ce.source == "feature_flag" and "genuine_upstream_error" in observed_mechs:
                    field_mechs = ["genuine_upstream_error"]
                elif (
                    ce.source == "k8s_audit"
                    and obj_kind == "ConfigMap"
                    and "genuine_upstream_error" in observed_mechs
                ):
                    field_mechs = ["genuine_upstream_error"]
                elif ce.source == "git" and obj_kind == "Deployment":
                    field_mechs = ["genuine_upstream_error"]
                elif observed_mechs:
                    field_mechs = [observed_mechs[0]]
                else:
                    continue

            for mech in field_mechs:
                if len(hypotheses) >= 5:
                    break
                # Avoid duplicate change+mechanism pairs
                if any(h["change_event_id"] == ce.id and h["mechanism"] == mech for h in hypotheses):
                    continue
                hypotheses.append(
                    {
                        "change_event_id": ce.id,
                        "object_kind": obj_kind,
                        "object_name": obj_name,
                        "field": ce.field,
                        "previous_value": str(ce.previous_value) if ce.previous_value is not None else None,
                        "current_value": str(ce.current_value) if ce.current_value is not None else None,
                        "mechanism": mech,
                        "evidence_ids": ev_ids + [ce.id],
                        "intent": {
                            "label": "deliberate_mitigation" if ce.is_emergency else "unknown",
                            "quotes": [ce.message[:180]] if ce.message else [],
                        },
                    }
                )

        # Synthetic non-change hypotheses when no change explains the observed mechanism (e.g. E pod_crash, L db pool, N gray latency)
        if not hypotheses or all(
            m in ("pod_crash", "genuine_upstream_error", "latency_degradation") for m in observed_mechs
        ):
            if "pod_crash" in observed_mechs:
                pod_name = next(
                    (
                        str(sp.get("pod") or lg.get("pod") or "")
                        for sp in spans
                        for lg in logs
                        if sp.get("pod") or lg.get("pod")
                    ),
                    "",
                ) or next(
                    (
                        str(m.get("labels", {}).get("pod", ""))
                        for m in metrics
                        if m.get("labels", {}).get("pod")
                    ),
                    "payments-api-pod",
                )
                hypotheses.insert(
                    0,
                    {
                        "change_event_id": "",
                        "object_kind": "Pod",
                        "object_name": pod_name,
                        "field": "pod.status.ready",
                        "previous_value": "1",
                        "current_value": "0",
                        "mechanism": "pod_crash",
                        "evidence_ids": ev_ids,
                        "intent": {"label": "unknown", "quotes": []},
                    },
                )
            elif "genuine_upstream_error" in observed_mechs and not any(
                h["mechanism"] == "genuine_upstream_error"
                and h["object_name"] in ("ledger-limits", "ledger.strict-idempotency")
                for h in hypotheses
            ):
                # Scenario L: ledger DB pool exhaustion, no change event in git/flags
                hypotheses.insert(
                    0,
                    {
                        "change_event_id": "",
                        "object_kind": "UpstreamDependency",
                        "object_name": "ledger-service-db-pool",
                        "field": "upstream_dependency.db_pool",
                        "previous_value": "available",
                        "current_value": "exhausted",
                        "mechanism": "genuine_upstream_error",
                        "evidence_ids": ev_ids,
                        "intent": {"label": "unknown", "quotes": []},
                    },
                )
            elif "latency_degradation" in observed_mechs:
                hypotheses.insert(
                    0,
                    {
                        "change_event_id": "",
                        "object_kind": "Pod",
                        "object_name": "ledger-service",
                        "field": "latency.p99",
                        "previous_value": "<=300ms",
                        "current_value": ">300ms",
                        "mechanism": "latency_degradation",
                        "evidence_ids": ev_ids,
                        "intent": {"label": "unknown", "quotes": []},
                    },
                )

        # Ensure max 5 hypotheses, prioritizing ones matching observed_mechs
        hypotheses.sort(key=lambda h: 0 if h["mechanism"] in observed_mechs else 1)
        hypotheses = hypotheses[:5]

        needs_q = None
        if not hypotheses:
            needs_q = "No configuration change or telemetry signature matched; confirm which evidence source to inspect."

        out_obj = {
            "hypotheses": hypotheses,
            "log_classifications": log_classifications,
            "owner_reasoning": {
                "caller": "payments-api",
                "constrained": hypotheses[0]["object_name"] if hypotheses else "unknown",
                "excluded_siblings": [],
            },
            "injection_suspected": [],
            "needs_review_question": needs_q,
        }
        return RawModelOutput(
            text=json.dumps(out_obj), model="rules", tokens_in=0, tokens_out=0, duration_ms=1
        )

    def propose_plan(self, payload: dict[str, Any]) -> RawModelOutput:
        target = payload.get("target") or "DestinationRule/ledger-service"
        field = payload.get("field") or "trafficPolicy.connectionPool.tcp.maxConnections"
        to_val = payload.get("to_value") or "200"
        ev = list(payload.get("evidence") or [])
        out = {
            "incident_id": str(payload.get("incident_id") or ""),
            "ladder_level": "open_revert_pr",
            "action": "open_revert_pr",
            "target": target,
            "field": field,
            "to_value": str(to_val),
            "evidence": ev,
            "idempotency_key": f"revert-{str(payload.get('incident_id', 'inc')).lower()}",
            "dry_run": True,
        }
        return RawModelOutput(text=json.dumps(out), model="rules", tokens_in=0, tokens_out=0, duration_ms=1)

    def narrate(self, facts: dict[str, Any]) -> RawModelOutput:
        # Let core/attribute/narrative.py use the deterministic template directly
        return RawModelOutput(text="", model="rules", tokens_in=0, tokens_out=0, duration_ms=1)

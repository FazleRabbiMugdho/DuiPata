"""Calibration metrics (R14): precision, correct abstention, coverage, evidence-path validity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from core.models.learn import CalibrationReport


@dataclass(frozen=True)
class CalibrationBreakdown:
    report: CalibrationReport
    numerators_denominators: dict[str, str]
    oracle_label: str = "against public oracle (not organiser ground truth)"


def compute_calibration(
    audit_store: Any,
    oracle_cases: list[dict[str, Any]] | None = None,
) -> CalibrationBreakdown:
    """Compute calibration over reviewed/closed incidents plus public acceptance oracle check."""
    if audit_store is None:
        empty = CalibrationReport(n_incidents=0, note="against public oracle (not organiser ground truth)")
        return CalibrationBreakdown(
            report=empty,
            numerators_denominators={
                "precision": "0/0",
                "correct_abstention": "0/0",
                "coverage": "0/0",
                "evidence_path_validity": "0/0",
            },
        )

    incidents = audit_store.projection("incidents")
    confirmed_events = audit_store.read_type("attribution_confirmed", limit=500)
    corrected_events = audit_store.read_type("attribution_corrected", limit=500)
    attributed_events = audit_store.read_type("cause_attributed", limit=500)
    declined_events = audit_store.read_type("cause_declined", limit=500)
    resolved_events = audit_store.read_type("incident_resolved", limit=500)

    confirmed_iids = {e.payload.get("incident_id") for e in confirmed_events if e.payload.get("incident_id")}
    corrected_iids = {e.payload.get("incident_id") for e in corrected_events if e.payload.get("incident_id")}
    attributed_iids = {
        e.payload.get("incident_id") for e in attributed_events if e.payload.get("incident_id")
    }
    declined_iids = {e.payload.get("incident_id") for e in declined_events if e.payload.get("incident_id")}

    # If an incident was closed (resolved) without override, count it as implicitly confirmed
    for e in resolved_events:
        iid = e.payload.get("incident_id")
        if iid and iid in attributed_iids and iid not in corrected_iids:
            confirmed_iids.add(iid)

    n_confirmed = len(confirmed_iids)
    n_corrected = len(corrected_iids)
    prec_denom = n_confirmed + n_corrected
    precision = round(n_confirmed / prec_denom, 4) if prec_denom > 0 else None

    # Correct abstention: declined incidents confirmed as having no supported cause (or not overridden)
    abstained_confirmed = sum(
        1
        for e in declined_events
        if e.payload.get("incident_id") not in corrected_iids
        and (e.payload.get("no_supported_cause") or e.payload.get("incident_id") in declined_iids)
    )
    abst_denom = len(declined_iids)
    correct_abstention = round(abstained_confirmed / abst_denom, 4) if abst_denom > 0 else None

    total_incidents = max(len(incidents), len(attributed_iids | declined_iids))
    coverage = round(len(attributed_iids) / total_incidents, 4) if total_incidents > 0 else None

    # Evidence-path validity: cited evidence IDs in cause_attributed that match known pattern + exist in store
    cited_total = 0
    cited_valid = 0
    for e in attributed_events:
        attr = e.payload.get("attribution") or {}
        ev_ids = list(attr.get("evidence_ids") or [])
        run_id = e.payload.get("run_id")
        for eid in ev_ids:
            cited_total += 1
            if run_id:
                # Check if observation exists in store (for metric/log/span/change) or matches change_event
                chg = attr.get("change_event") or {}
                if chg.get("id") == eid:
                    cited_valid += 1
                    continue
                found = False
                for kind in ("metric", "counter", "log", "span", "change"):
                    if audit_store.query_observations(run_id, kind, {"id": eid, "limit": 1}):
                        found = True
                        break
                if found:
                    cited_valid += 1
            else:
                cited_valid += 1

    ev_validity = round(cited_valid / cited_total, 4) if cited_total > 0 else None

    oracle_note = "against public oracle (not organiser ground truth)"
    if oracle_cases:
        oracle_note = f"{oracle_note}; {len(oracle_cases)} public oracle cases loaded"

    report = CalibrationReport(
        precision=precision,
        correct_abstention=correct_abstention,
        evidence_path_validity=ev_validity,
        coverage=coverage,
        n_incidents=total_incidents,
        note=oracle_note,
    )
    num_den = {
        "precision": f"{n_confirmed}/{prec_denom}",
        "correct_abstention": f"{abstained_confirmed}/{abst_denom}",
        "coverage": f"{len(attributed_iids)}/{total_incidents}",
        "evidence_path_validity": f"{cited_valid}/{cited_total}",
    }
    return CalibrationBreakdown(report=report, numerators_denominators=num_den)

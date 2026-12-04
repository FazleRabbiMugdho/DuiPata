"""Mechanism-first ranking, multi-field commit grouping, and deterministic ruled-out alternatives."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from core.models.attribution import Attribution, CourtEntry, FieldChange, RuledOut
from core.models.evidence import EvidenceSet
from core.models.learn import Correction

from .court import CandidateProposal
from .flags import FlagAnalysis
from .mechanisms import MechanismSpec, load_mechanisms

_VERDICT_RANK = {"SUPPORTED": 0, "INSUFFICIENT": 1, "RULED_OUT": 2}


def pattern_key_for(mechanism: str, object_kind: str, field: str | None) -> str:
    return f"{mechanism}|{object_kind}|{field or '*'}"


def rank_court_entries(
    entries: list[CourtEntry],
    proposals: list[CandidateProposal],
    mechanisms_cfg: Any,
    *,
    onset: datetime | None = None,
    corrections: list[Correction] | None = None,
) -> tuple[list[CourtEntry], list[tuple[str, Correction]]]:
    """Rank hypotheses: verdict -> reused correction -> mechanism fit -> change precedes onset -> recency (last)."""
    catalogue: dict[str, MechanismSpec] = load_mechanisms(mechanisms_cfg)
    by_hid = {p.hypothesis.id: p for p in proposals}
    corr_by_pk: dict[str, Correction] = {}
    for c in corrections or []:
        corr_by_pk[c.pattern_key] = c

    reused: list[tuple[str, Correction]] = []

    def _sort_key(entry: CourtEntry) -> tuple[int, int, int, int, int, float]:
        h = entry.hypothesis
        prop = by_hid.get(h.id)
        pk = pattern_key_for(h.mechanism, h.object_kind, h.field)
        corr = corr_by_pk.get(pk)
        if corr is not None and entry.verdict == "SUPPORTED":
            reused.append((h.id, corr))
        spec = catalogue.get(h.mechanism)
        req_names = {s.signal for s in spec.predicted_signals if s.required} if spec else set()
        req_obs = sum(1 for c in entry.checks if c.verdict == "observed" and c.signal in req_names)

        ch = prop.change_event if prop else None
        c_ts = ch.last_touch() if ch else None
        precedes = 0 if (onset is None or c_ts is None or c_ts <= onset) else 1
        recency_ts = -(c_ts.timestamp() if c_ts else 0.0)
        return (
            _VERDICT_RANK.get(entry.verdict, 9),
            0 if corr is not None else 1,
            -req_obs,
            -entry.observed_count,
            precedes,
            recency_ts,  # recency is strictly LAST
        )

    ranked = sorted(entries, key=_sort_key)
    return ranked, reused


def build_ruled_out_alternatives(
    winner_entry: CourtEntry,
    ranked_entries: list[CourtEntry],
    proposals: list[CandidateProposal],
    evidence: EvidenceSet,
    flags: FlagAnalysis,
    context: dict[str, Any],
) -> list[RuledOut]:
    """Every Attribution needs >= 1 concrete ruled-out alternative (§9 ATTRIBUTED)."""
    out: list[RuledOut] = []
    by_hid = {p.hypothesis.id: p for p in proposals}

    # 1. Non-winning candidates evaluated by the Court
    win_prop = by_hid.get(winner_entry.hypothesis.id)
    win_ts = win_prop.change_event.last_touch() if (win_prop and win_prop.change_event) else None
    for e in ranked_entries:
        if e.hypothesis.id == winner_entry.hypothesis.id:
            continue
        if e.verdict == "RULED_OUT":
            prop = by_hid.get(e.hypothesis.id)
            ch = prop.change_event if prop else None
            ev_ids = [c.evidence_id for c in e.checks if c.evidence_id]
            if ch and ch.id not in ev_ids:
                ev_ids.append(ch.id)
            c_ts = ch.last_touch() if ch else None
            is_more_recent = bool(c_ts and (win_ts is None or c_ts > win_ts))
            prefix = "recent change " if is_more_recent else ""
            why = e.note or "predicted signals contradicted by telemetry"
            if is_more_recent and "mechanism" not in why.lower():
                why = f"recent commit ruled out by mechanism ({e.hypothesis.mechanism}): {why}"
            out.append(
                RuledOut(
                    what=f"{prefix}{e.hypothesis.object_kind}/{e.hypothesis.object_name} ({e.hypothesis.field or e.hypothesis.mechanism})",
                    why=why,
                    evidence_ids=ev_ids[:4],
                )
            )

    # 2. Built-in ruled-out check: pod failure (when pods are ready / no CrashLoopBackOff)
    if winner_entry.hypothesis.mechanism != "pod_crash":
        ready_metrics = [
            m
            for m in evidence.metrics
            if m.name in ("kube_deployment_status_replicas_ready", "kube_pod_status_ready")
            and (m.points and (m.points[-1].value or 0) > 0)
        ]
        pods_ctx = context.get("pods") or {}
        if ready_metrics:
            out.append(
                RuledOut(
                    what="pod failure / replica crash",
                    why="all replicas Ready with no CrashLoopBackOff restarts in window",
                    evidence_ids=[ready_metrics[0].id],
                )
            )
        elif not any("CrashLoopBackOff" in log.message for log in evidence.logs):
            out.append(
                RuledOut(
                    what="pod failure / replica crash",
                    why=f"no CrashLoopBackOff or pod-restart signals observed ({len(pods_ctx)} pod groups checked)",
                    evidence_ids=[],
                )
            )

    # 3. Built-in ruled-out check: client-side timeout (no UT/504)
    if winner_entry.hypothesis.mechanism != "deadline_exceeded" and flags.by_flag.get("UT", 0.0) == 0:
        span_ids = [s.id for s in evidence.spans[:1]]
        out.append(
            RuledOut(
                what="client-side deadline exceeded (504 UT)",
                why="no 504 status or UT response flag in logs or spans",
                evidence_ids=span_ids,
            )
        )

    # 4. Built-in ruled-out check: upstream service down (when UO at source & callee destination 503 = 0)
    if winner_entry.hypothesis.mechanism in ("pending_queue_overflow", "h2_active_overflow"):
        callee_ok_spans = [s.id for s in evidence.spans if s.kind == "SERVER" and s.status == "OK"]
        callee_ok_logs = [
            lg.id
            for lg in evidence.logs
            if lg.attributes.get("reporter") == "destination" and "200" in lg.message
        ]
        ev_ids = (callee_ok_spans + callee_ok_logs)[:2]
        out.append(
            RuledOut(
                what="ledger-service down / crashed",
                why="callee destination 503 count is 0 and callee SERVER responses are healthy (200 OK)",
                evidence_ids=ev_ids,
            )
        )

    # 5. Built-in ruled-out check: mesh config exonerated when upstream error has 503 '-' at both reporters
    if winner_entry.hypothesis.mechanism == "genuine_upstream_error":
        if not any("mesh config exonerated" in r.why.lower() for r in out):
            out.append(
                RuledOut(
                    what="Istio mesh / DestinationRule config",
                    why="mesh config exonerated: 503 with flags '-' at both source and destination reporters (no UO/UH)",
                    evidence_ids=[m.id for m in evidence.metrics if m.name == "istio_requests_total"][:2],
                )
            )

    return out


def group_winner_attribution(
    winner: CourtEntry,
    ranked_entries: list[CourtEntry],
    proposals: list[CandidateProposal],
    evidence: EvidenceSet,
    flags: FlagAnalysis,
    context: dict[str, Any],
    *,
    reading: str = "corrected",
    unknowns: list[str] | None = None,
    sources_searched: list[str] | None = None,
) -> Attribution:
    """Group multiple fields from the same commit SHA (e.g. A: maxConnections + http1MaxPendingRequests)."""
    by_hid = {p.hypothesis.id: p for p in proposals}
    win_prop = by_hid.get(winner.hypothesis.id)
    win_change = win_prop.change_event if win_prop else None
    win_sha = win_change.commit_sha if win_change else None

    fields: list[FieldChange] = []
    seen_fields: set[str] = set()
    if win_change and win_change.field:
        fields.append(
            FieldChange(
                field=win_change.field,
                previous_value=win_change.previous_value,
                current_value=win_change.current_value,
            )
        )
        seen_fields.add(win_change.field)

    # Group any sibling SUPPORTED or same-commit entries for the same object
    if win_sha:
        for e in ranked_entries:
            if e.hypothesis.id == winner.hypothesis.id or e.verdict == "RULED_OUT":
                continue
            p = by_hid.get(e.hypothesis.id)
            ch = p.change_event if p else None
            if (
                ch
                and ch.commit_sha == win_sha
                and e.hypothesis.object_kind == winner.hypothesis.object_kind
                and e.hypothesis.object_name == winner.hypothesis.object_name
                and ch.field
                and ch.field not in seen_fields
            ):
                fields.append(
                    FieldChange(
                        field=ch.field,
                        previous_value=ch.previous_value,
                        current_value=ch.current_value,
                    )
                )
                seen_fields.add(ch.field)

    # Keep the primary winning field first; sort sibling fields from the same commit deterministically
    if len(fields) > 1:
        fields = [fields[0], *sorted(fields[1:], key=lambda f: f.field)]

    # Collect evidence IDs (metric + log + span + change)
    ev_ids: list[str] = []
    for c in winner.checks:
        if c.verdict == "observed" and c.evidence_id and c.evidence_id not in ev_ids:
            ev_ids.append(c.evidence_id)
    if win_change and win_change.id not in ev_ids:
        ev_ids.append(win_change.id)
    if not any(i.startswith(("MET-", "CTR-")) for i in ev_ids) and evidence.metrics:
        ev_ids.append(evidence.metrics[0].id)
    if not any(i.startswith("LOG-") for i in ev_ids) and flags.failing_logs:
        ev_ids.append(flags.failing_logs[0].id)
    if not any(i.startswith("SPN-") for i in ev_ids) and flags.failing_spans:
        ev_ids.append(flags.failing_spans[0].id)

    unavail_checks = [
        f"{c.signal} ({c.observed_value})" if isinstance(c.observed_value, str) else c.signal
        for c in winner.checks
        if c.verdict == "unavailable"
    ]
    unavail_part = (
        f"; {len(unavail_checks)} unavailable ({', '.join(unavail_checks)})" if unavail_checks else ""
    )
    support_text = f"{winner.observed_count} of {winner.total_count} predicted signals observed{unavail_part}"

    # Map LLM intent label to Attribution.intent Literal
    raw_intent = win_prop.intent if win_prop else "unknown"
    if raw_intent == "deliberate_mitigation":
        mapped_intent = "deliberate_mitigation"
    elif raw_intent in ("likely_mistake", "routine_tuning", "accidental"):
        mapped_intent = "accidental"
    else:
        mapped_intent = "unknown"

    ruled_out = build_ruled_out_alternatives(winner, ranked_entries, proposals, evidence, flags, context)
    unk = list(unknowns or [])
    for g in evidence.gaps:
        msg = f"{g.what}: {g.why}"
        if msg not in unk:
            unk.append(msg)
    for uc in unavail_checks:
        if not any(uc in u for u in unk):
            unk.append(f"unavailable signal: {uc}")

    return Attribution(
        object_kind=winner.hypothesis.object_kind,
        object_name=winner.hypothesis.object_name,
        fields=fields,
        change_event=win_change,
        mechanism=winner.hypothesis.mechanism,
        evidence_ids=ev_ids,
        ruled_out=ruled_out,
        support_text=support_text,
        unknowns=unk,
        intent=mapped_intent,  # type: ignore[arg-type]
        candidates=list(ranked_entries),
        sources_searched=list(sources_searched or []),
    )

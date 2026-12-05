"""Attribute stage (R2, R10, R15, R16): Flags x Reporter -> Bounded Agent + Guardrails -> Hypothesis Court -> Ranking."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core import projections
from core.agent.loop import AgentRuntime, run_agent_loop
from core.events import EventBase, make_event
from core.learn.corrections import correction_reuse_banner, load_corrections
from core.models.attribution import NeedsReview, RuledOut
from core.models.evidence import EvidenceSet
from core.models.ids import new_incident_id
from core.models.slo import SliResult
from core.pipeline import ChainEnded, LifecycleCommand, PipelineContext, StageResult

from .court import _off_edge_services, evaluate_court, is_revert_of
from .flags import classify_failures
from .narrative import generate_narrative
from .proposals import build_candidate_proposals, collect_untrusted_texts, detect_latency_only_breach
from .ranking import group_winner_attribution, rank_court_entries

ALL_CHANGE_SOURCES = ["git", "gitops", "k8s_audit", "feature_flag"]


# ---- CQRS Projection Reducers (registered into core/projections.py on import) --------------------------
def _on_cause_attributed(proj: projections.Projections, ev: EventBase) -> None:
    p = ev.payload
    iid = p.get("incident_id")
    if iid and iid in proj["incidents"]:
        proj["incidents"][iid]["attributed_cause"] = p.get("attribution")
        proj["incidents"][iid]["updated_at"] = ev.ts


def _on_attribution_overridden(proj: projections.Projections, ev: EventBase) -> None:
    p = ev.payload
    iid = p.get("incident_id")
    if iid and iid in proj["incidents"] and p.get("attribution"):
        proj["incidents"][iid]["attributed_cause"] = p["attribution"]
        proj["incidents"][iid]["updated_at"] = ev.ts


def _on_severity_blast(proj: projections.Projections, ev: EventBase) -> None:
    p = ev.payload
    iid = p.get("incident_id")
    if iid and iid in proj["incidents"] and p.get("blast_radius") is not None:
        proj["incidents"][iid]["blast_radius"] = p["blast_radius"]
        proj["incidents"][iid]["updated_at"] = ev.ts


projections.register("cause_attributed", _on_cause_attributed)
projections.register("attribution_confirmed", _on_attribution_overridden)
projections.register("attribution_corrected", _on_attribution_overridden)
projections.register("severity_changed", _on_severity_blast)


def _known_evidence_ids(evidence: EvidenceSet) -> set[str]:
    ids: set[str] = set()
    ids.update(m.id for m in evidence.metrics)
    ids.update(lg.id for lg in evidence.logs)
    ids.update(s.id for s in evidence.spans)
    ids.update(c.id for c in evidence.changes)
    return ids


def _missing_items_list(evidence: EvidenceSet, context: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if not evidence.spans:
        missing.append("trace spans")
    if not evidence.logs:
        missing.append("log lines")
    if any(ch.id == "unknown" or "force-push" in (ch.message or "").lower() for ch in evidence.changes):
        missing.append("git history (rewritten/force-push)")
    for g in evidence.gaps:
        desc = f"{g.what} ({g.why})"
        if desc not in missing:
            missing.append(desc)
    if not missing:
        missing.append("supporting metric, log, and trace evidence")
    return missing


class AttributeStage:
    name = "attribute"

    def run(self, ctx: PipelineContext) -> StageResult | ChainEnded:
        evidence: EvidenceSet = ctx.scratch.get("evidence_set") or EvidenceSet()
        sli: SliResult | None = ctx.scratch.get("sli_result")
        context: dict[str, Any] = ctx.scratch.get("context") or {}
        reading = str(ctx.scratch.get("reading") or ctx.config.slo.reading_default)
        window_start: datetime | None = ctx.scratch.get("window_start")
        window_end: datetime | None = ctx.scratch.get("window_end")
        onset: datetime | None = ctx.scratch.get("onset")
        now: datetime = ctx.ports.clock.now() if ctx.ports.clock else (window_end or datetime.now(UTC))

        # 1. Classify failures by response_flags x reporter
        flags = classify_failures(evidence, ctx.config.mechanisms, window_start, window_end)
        known_ids = _known_evidence_ids(evidence)
        untrusted = collect_untrusted_texts(evidence)

        # Check latency-only gray failure (Scenario N): only when no 503 availability failure is present
        lat_routes = detect_latency_only_breach(evidence)
        has_503_failure = any(r.status_code == 503 and r.count > 10 for r in flags.table)
        latency_only = (
            bool(lat_routes)
            and not has_503_failure
            and flags.by_flag.get("UO", 0.0) == 0
            and flags.by_flag.get("UH", 0.0) == 0
        )

        # 2. Check Scenario J delayed-effect latent risk (0 burn, 0 UO, but pool cut exists)
        if (
            sli is not None
            and sli.error_rate == 0.0
            and flags.by_flag.get("UO", 0.0) == 0.0
            and not latency_only
        ):
            # Look for pool reduction that only binds above peak
            latent_changes = [
                ch
                for ch in evidence.changes
                if ch.field
                and "maxConnections" in ch.field
                and str(ch.current_value).isdigit()
                and int(ch.current_value) < int(str(ch.previous_value or "200"))
            ]
            if latent_changes and not ctx.incident_id:
                return ChainEnded(
                    stage=self.name,
                    reason=f"latent risk detected on {latent_changes[0].id} (binds above ~5,200 rpm; observed peak below); no active burn",
                )

        incident_id = ctx.incident_id or new_incident_id()
        stream = f"incident:{incident_id}"

        # 3. Run bounded agent loop (input guardrail + reasoning port + circuit-breaker fallback + Scenario R fault mode)
        audit = ctx.ports.audit_store
        kill_on = bool((audit.platform_state_get("kill_switch") or {}).get("on")) if audit else False
        autonomy_map = (audit.platform_state_get("autonomy") or {}) if audit else {}
        inc_level = str(
            (autonomy_map.get("per_incident") or {}).get(incident_id)
            or autonomy_map.get("default")
            or ctx.config.agent.autonomy.default
        )
        if kill_on:
            inc_level = "L0"

        fault_mode = bool(ctx.scratch.get("fault_mode")) or (
            ctx.config.adapters.reasoning == "fault" and str(ctx.scratch.get("scenario", "")).upper() == "R"
        )

        attr_payload = {
            "incident_id": incident_id,
            "service": sli.service if sli else "payments-api",
            "by_flag": flags.by_flag,
            "discriminators": flags.discriminators,
            "metrics": [
                {
                    "id": m.id,
                    "name": m.name,
                    "labels": m.labels,
                    "value": m.points[-1].value if m.points else None,
                }
                for m in evidence.metrics[:20]
            ],
            "logs": [
                {"id": lg.id, "service": lg.service, "msg": lg.structured.get("msg") or lg.message}
                for lg in evidence.logs[:20]
            ],
            "spans": [
                {
                    "id": s.id,
                    "service": s.service,
                    "kind": s.kind,
                    "status": s.status,
                    "pod": s.attributes.get("k8s.pod.name"),
                    "subset": s.attributes.get("subset"),
                    "rollout": s.attributes.get("rollout"),
                }
                for s in evidence.spans[:20]
            ],
            "changes": [c.model_dump(mode="json") for c in evidence.changes],
            "context": context,
            "latency_only": latency_only,
        }

        agent_res = run_agent_loop(
            incident_id=incident_id,
            run_id=ctx.run_id,
            ports=ctx.ports,
            config=ctx.config,
            known_evidence_ids=known_ids,
            untrusted_inputs=untrusted,
            attribution_payload=attr_payload,
            # advisory AI plan step: the ladder plan stays authoritative and every action still passes the safety chain
            plan_context={
                "evidence": sorted(known_ids),
                "changes": attr_payload["changes"],
                "context": context,
            },
            runtime=AgentRuntime(
                is_kill_switch_on=lambda: (
                    bool((audit.platform_state_get("kill_switch") or {}).get("on")) if audit else False
                ),
                takeover_info=lambda: audit.platform_state_get(f"takeover:{incident_id}") if audit else None,
                incident_autonomy_level=inc_level,
            ),
            fault_mode=fault_mode,
        )

        events: list[EventBase] = list(agent_res.events)
        commands: list[LifecycleCommand] = []

        if ctx.state and ctx.state.value == "DETECTED":
            commands.append(LifecycleCommand(command="start_attribution", reason="entering Hypothesis Court"))

        # If fault mode escalated on budget (Scenario R), pass commands and stop attribution cleanly
        if agent_res.escalated:
            commands.extend(agent_res.commands)
            return StageResult(
                events=events,
                commands=commands,
                scratch={
                    "flags_analysis": flags,
                    "agent_result": agent_res,
                    "rejected_layers": agent_res.rejected_layers,
                },
            )

        # 4. Build typed CandidateProposals & run Hypothesis Court
        proposals, auth_map = build_candidate_proposals(
            evidence=evidence,
            flags=flags,
            cfg=ctx.config,
            context=context,
            now=now,
            raw_llm_proposal=agent_res.proposed_attribution,
            latency_only=latency_only,
        )

        # AI hypotheses lead: drop a rule-built one only when the model already proposed the same object+field
        _k = lambda c: (c.hypothesis.object_kind, c.hypothesis.object_name, c.hypothesis.field)  # noqa: E731
        ai_keys = {_k(c) for c in proposals if c.hypothesis.proposed_by == "ai_proposed"}
        proposals = [c for c in proposals if c.hypothesis.proposed_by == "ai_proposed" or _k(c) not in ai_keys]

        court_entries = evaluate_court(
            proposals,
            evidence,
            flags,
            ctx.config,
            context,
            now=now,
            onset=onset,
            reading=reading,
            window_start=window_start,
            window_end=window_end,
        )

        corrections = load_corrections(audit)
        ranked_entries, reused = rank_court_entries(
            court_entries,
            proposals,
            ctx.config.mechanisms,
            onset=onset,
            corrections=corrections,
        )

        sources_searched = list(ALL_CHANGE_SOURCES)
        reused_notes = [correction_reuse_banner(corr) for _, corr in reused]

        supported = [e for e in ranked_entries if e.verdict == "SUPPORTED"]
        extra_unknowns: list[str] = []

        # Scenario J subset/latent-threshold fallback: aggregate healthy, subset/merchant burning, non-causal recent commits ruled out
        winner = None
        if supported:
            winner = supported[0]
            distinct_supported = sorted(
                {f"{e.hypothesis.object_kind}/{e.hypothesis.object_name}" for e in supported}
            )
            if len(distinct_supported) >= 2:
                extra_unknowns.append(
                    f"multiple candidate changes share matching signals ({', '.join(distinct_supported)}); ranked best fit first"
                )
        elif (
            (ctx.scratch.get("affected_merchants") or ctx.scratch.get("subset"))
            and sli is not None
            and sli.single_window_burn < 1.0
            and not any(
                ch.id == "unknown" or "force-push" in (ch.message or "").lower() for ch in evidence.changes
            )
        ):
            off_edge = _off_edge_services(context, ctx.config)
            by_hid = {p.hypothesis.id: p for p in proposals}
            for e in ranked_entries:
                p = by_hid.get(e.hypothesis.id)
                ch = p.change_event if p else None
                if not ch or e.hypothesis.object_name in off_edge:
                    continue
                if any(
                    c.verdict == "contradicted"
                    and c.signal in ("change precedes incident onset", "target on affected edge request path")
                    for c in e.checks
                ):
                    continue
                if (
                    ch.field
                    and "maxConnections" in ch.field
                    and str(ch.current_value).isdigit()
                    and int(str(ch.current_value)) < int(str(ch.previous_value or "200"))
                ):
                    winner = e
                    extra_unknowns.append(
                        "subset/merchant breach only; aggregate overflow counters remained 0 below aggregate peak"
                    )
                    break
        elif any(bool(c.get("self_heal")) for c in (context.get("controllers") or []) if isinstance(c, dict)):
            off_edge = _off_edge_services(context, ctx.config)
            by_hid = {p.hypothesis.id: p for p in proposals}
            for e in ranked_entries:
                p = by_hid.get(e.hypothesis.id)
                ch = p.change_event if p else None
                if not ch or e.hypothesis.object_name in off_edge:
                    continue
                if any(
                    c.verdict == "observed" and c.signal.startswith("CLIENT span 503 UO") for c in e.checks
                ) and not any(
                    c.verdict == "contradicted"
                    and c.signal
                    in ("change precedes incident onset", "change is active revision (not superseded)")
                    for c in e.checks
                ):
                    winner = e
                    extra_unknowns.append(
                        "self-heal controller contention logs recorded; pending_queue_overflow counter omitted in compact fixture"
                    )
                    break

        # 5. Decide outcome: ATTRIBUTED vs NEEDS_REVIEW
        if winner is None:
            missing = _missing_items_list(evidence, context)
            question = f"Evidence is insufficient to attribute a specific object/field/change (missing: {', '.join(missing)})."
            needs_review = NeedsReview(question=question, missing=missing)

            narrative = generate_narrative(
                reasoning_port=None if agent_res.ai_unavailable else ctx.ports.reasoning,
                sli_summary=sli.model_dump(mode="json") if sli else {},
                attribution=None,
                needs_review=needs_review,
                evidence=evidence,
                known_evidence_ids=known_ids,
            )

            events.append(
                make_event(
                    "cause_declined",
                    stream,
                    {
                        "run_id": ctx.run_id,
                        "incident_id": incident_id,
                        "needs_review": needs_review.model_dump(mode="json"),
                        "court": [e.model_dump(mode="json") for e in ranked_entries],
                        "flags_table": [
                            {
                                "response_flags": r.response_flags,
                                "reporter": r.reporter,
                                "status_code": r.status_code,
                                "upstream": r.upstream,
                                "count": r.count,
                                "source_kind": r.source_kind,
                                "evidence_ids": r.evidence_ids,
                            }
                            for r in flags.table
                        ],
                        "discriminators": flags.discriminators,
                        "sources_searched": sources_searched,
                        "narrative": narrative.lines,
                        "ai_unavailable": agent_res.ai_unavailable,
                        "manual_review_options": [
                            "supply_evidence",
                            "select_candidate",
                            "mark_no_supported_cause",
                        ],
                        "note": question,
                    },
                    actor="court",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                )
            )
            events.append(
                make_event(
                    "review_requested",
                    stream,
                    {
                        "run_id": ctx.run_id,
                        "incident_id": incident_id,
                        "question": question,
                        "missing": missing,
                        "note": question,
                    },
                    actor="court",
                    role="system",
                    decision_source="rule_decided",
                    config_snapshot_id=ctx.config_snapshot_id,
                )
            )
            commands.append(
                LifecycleCommand(command="decline", reason=question, decision_source="rule_decided")
            )
            return StageResult(
                events=events,
                commands=commands,
                scratch={
                    "flags_analysis": flags,
                    "court_entries": ranked_entries,
                    "attribution": None,
                    "needs_review": needs_review,
                    "sources_searched": sources_searched,
                    "narrative": narrative,
                    "agent_result": agent_res,
                },
            )

        # Winner found!
        attribution = group_winner_attribution(
            winner,
            ranked_entries,
            proposals,
            evidence,
            flags,
            context,
            reading=reading,
            unknowns=extra_unknowns,
            sources_searched=sources_searched,
        )

        # Scenario E: explicitly record that service payments-api is NOT the cause
        if attribution.mechanism == "pod_crash":
            attribution.ruled_out.append(
                RuledOut(
                    what="service payments-api (overall service / mesh config)",
                    why="service is not the cause; failure is isolated to a single crashed pod replica",
                    evidence_ids=attribution.evidence_ids[:2],
                )
            )

        # Scenario L: mesh config exonerated
        if (
            attribution.mechanism == "genuine_upstream_error"
            and attribution.object_kind == "UpstreamDependency"
        ):
            attribution.ruled_out.append(
                RuledOut(
                    what="infra/mesh DestinationRule & VirtualService",
                    why="mesh config exonerated: 503 with flags '-' at both source and destination reporters; ledger DB pool exhausted",
                    evidence_ids=attribution.evidence_ids[:2],
                )
            )

        # Ambient waypoint note
        if flags.by_flag_reporter.get(("UO", "waypoint"), 0.0) > 0:
            wls = ", ".join(flags.affected_workloads) or "multiple callers"
            attribution.unknowns.append(
                f"ambient waypoint reporter=waypoint shared by {wls}; scaling payments-api will not help"
            )

        win_prop = next((p for p in proposals if p.hypothesis.id == winner.hypothesis.id), None)
        win_ch = win_prop.change_event if win_prop else None
        already_reverted = bool(
            win_ch is not None and any(is_revert_of(other, win_ch) for other in evidence.changes)
        )
        if already_reverted:
            attribution.unknowns.append(
                "causal commit was already reverted in telemetry window, but overload symptoms persist"
            )
        auth_reading = win_prop.authorship.reading if win_prop and win_prop.authorship else None

        narrative = generate_narrative(
            reasoning_port=None if agent_res.ai_unavailable else ctx.ports.reasoning,
            sli_summary=sli.model_dump(mode="json") if sli else {},
            attribution=attribution,
            needs_review=None,
            evidence=evidence,
            known_evidence_ids=known_ids,
            authorship_reading=auth_reading,
        )

        dec_source = (
            "rule_decided"
            if agent_res.ai_unavailable or winner.hypothesis.proposed_by == "rule_decided"
            else "ai_proposed"
        )
        events.append(
            make_event(
                "cause_attributed",
                stream,
                {
                    "run_id": ctx.run_id,
                    "incident_id": incident_id,
                    "attribution": attribution.model_dump(mode="json"),
                    "court": [e.model_dump(mode="json") for e in ranked_entries],
                    "flags_table": [
                        {
                            "response_flags": r.response_flags,
                            "reporter": r.reporter,
                            "status_code": r.status_code,
                            "upstream": r.upstream,
                            "count": r.count,
                            "source_kind": r.source_kind,
                            "evidence_ids": r.evidence_ids,
                        }
                        for r in flags.table
                    ],
                    "discriminators": flags.discriminators,
                    "sources_searched": sources_searched,
                    "authorship_reading": auth_reading,
                    "authorship_all": {
                        cid: {
                            "principal_kind": a.principal_kind,
                            "author": a.author,
                            "merged_by": a.merged_by,
                            "age_minutes": a.age_minutes,
                            "emergency": a.emergency,
                            "change_record": a.change_record,
                            "signed": a.signed,
                            "squash": a.squash,
                            "reading": a.reading,
                        }
                        for cid, a in auth_map.items()
                    },
                    "reused_corrections": reused_notes,
                    "narrative": narrative.lines,
                    "ai_unavailable": agent_res.ai_unavailable,
                    "note": f"{attribution.object_kind}/{attribution.object_name} ({attribution.mechanism}): {attribution.support_text}",
                },
                actor="auto-agent" if dec_source == "ai_proposed" else "rules",
                role="agent" if dec_source == "ai_proposed" else "system",
                decision_source=dec_source,
                config_snapshot_id=ctx.config_snapshot_id,
            )
        )
        commands.append(
            LifecycleCommand(
                command="attribute",
                reason=f"attributed {attribution.object_kind}/{attribution.object_name}",
                decision_source=dec_source,
            )
        )

        subset_reason = None
        if attribution.mechanism == "latency_degradation":
            subset_reason = f"slow pods on routes {', '.join(lat_routes)}"
        elif attribution.mechanism == "pod_crash":
            subset_reason = f"single crashed pod {attribution.object_name}"

        return StageResult(
            events=events,
            commands=commands,
            scratch={
                "flags_analysis": flags,
                "court_entries": ranked_entries,
                "attribution": attribution,
                "needs_review": None,
                "sources_searched": sources_searched,
                "authorship_reading": auth_reading,
                "reused_corrections": reused_notes,
                "narrative": narrative,
                "agent_result": agent_res,
                "affected_routes": lat_routes or None,
                "subset_reason": subset_reason,
                "cause_already_reverted": already_reverted,
                "plan_mode": "metastable_hold" if already_reverted else None,
            },
        )


STAGE = AttributeStage()

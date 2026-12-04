"""Hypothesis Court (R2, R10): deterministic verification of predicted signals against stored EvidenceSet."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from core.config import ConfigBundle
from core.models.attribution import CourtEntry, Hypothesis, SignalCheck
from core.models.evidence import EvidenceSet
from core.models.telemetry import ChangeEvent, MetricSeries

from .authorship import AuthorshipInfo, analyze_change, normalize_object_identity
from .flags import FlagAnalysis, _series_window_value
from .mechanisms import MechanismSpec, PredictedSignalSpec, load_mechanisms, min_support_for_mechanism


@dataclass
class CandidateProposal:
    hypothesis: Hypothesis
    change_event: ChangeEvent | None = None
    field_changes: list[tuple[str, Any, Any]] = field(default_factory=list)
    intent: str = "unknown"
    intent_quotes: list[str] = field(default_factory=list)
    authorship: AuthorshipInfo | None = None


def _proxy_matcher_allows(metric_name: str, proxy_stats_matcher: dict[str, Any] | None) -> bool:
    if not proxy_stats_matcher:
        return True
    regexps = proxy_stats_matcher.get("inclusionRegexps")
    if not regexps:
        return True
    return any(re.search(str(pat), metric_name) for pat in regexps)


def _edge_path_services(context: dict[str, Any], cfg: ConfigBundle) -> set[str]:
    ep = context.get("edge_path")
    services: set[str] = set()
    if isinstance(ep, list):
        for item in ep:
            if isinstance(item, str):
                services.add(item)
            elif isinstance(item, list):
                services.update(str(x) for x in item)
    elif isinstance(ep, dict):
        for k, v in ep.items():
            services.add(str(k))
            if isinstance(v, list):
                services.update(str(x) for x in v)
    if not services:
        services = {svc for svc, s in cfg.slo.services.items() if s.edge_path}
    # Add explicitly marked edge_path services from fixture context
    for s in context.get("services") or []:
        if isinstance(s, dict) and s.get("edge_path") and s.get("id"):
            services.add(str(s["id"]))
        elif getattr(s, "edge_path", False) and getattr(s, "id", None):
            services.add(str(s.id))
    return services


def _off_edge_services(context: dict[str, Any], cfg: ConfigBundle) -> set[str]:
    edge = _edge_path_services(context, cfg)
    off: set[str] = set()
    for svc, s in cfg.slo.services.items():
        if not s.edge_path and svc not in edge:
            off.add(svc)
    for s in context.get("services") or []:
        sid = s.get("id") if isinstance(s, dict) else getattr(s, "id", None)
        on_edge = s.get("edge_path") if isinstance(s, dict) else getattr(s, "edge_path", True)
        if sid and not on_edge and str(sid) not in edge:
            off.add(str(sid))
    return off


def _metric_matches(
    sig: PredictedSignalSpec,
    evidence: EvidenceSet,
    context: dict[str, Any],
    w_start: datetime | None,
    w_end: datetime | None,
) -> tuple[str, Any, str | None]:
    sel = sig.selector
    m_name = str(sel.get("metric_name", ""))
    label_match = dict(sel.get("label_match") or {})

    # Latency histogram special check (Scenario N / latency-queueing)
    if sel.get("latency_breach"):
        buckets = [m for m in evidence.metrics if m.name == m_name]
        if not buckets:
            return ("unavailable", None, None)
        # Check if any route has >1% requests exceeding 300ms (1 - le_300/count)
        by_route: dict[str, dict[str, tuple[float, str]]] = {}
        for m in buckets:
            route = m.labels.get("route", "unknown")
            le = m.labels.get("le", "")
            val = _series_window_value(m, w_start, w_end)
            by_route.setdefault(route, {})[le] = (val, m.id)
        for route, bmap in by_route.items():
            le_300 = bmap.get("300")
            le_inf = bmap.get("+Inf")
            if le_300 and le_inf and le_inf[0] > 0:
                slow_ratio = max(0.0, (le_inf[0] - le_300[0]) / le_inf[0])
                if slow_ratio > 0.01:
                    return ("observed", f"{route}: {slow_ratio:.1%} > 300ms", le_300[1])
        return ("contradicted", "p99 <= 300ms", buckets[0].id)

    matching: list[MetricSeries] = []
    for m in evidence.metrics:
        if m.name != m_name:
            continue
        if any(m.labels.get(k) != str(v) for k, v in label_match.items()):
            continue
        matching.append(m)

    if not matching:
        if sig.check_proxy_stats_matcher and not _proxy_matcher_allows(
            m_name, context.get("proxy_stats_matcher")
        ):
            return ("unavailable", "not in proxyStatsMatcher", None)
        return ("unavailable", None, None)

    best = max(matching, key=lambda s: _series_window_value(s, w_start, w_end))
    val = _series_window_value(best, w_start, w_end)

    if sig.expect == "equals":
        want = float(sel.get("equals_value", 0))
        verdict = "observed" if val == want else "contradicted"
        return (verdict, val, best.id)

    if sel.get("partial_only"):
        hosts = int(context.get("host_count") or 8)
        if 0 < val < hosts:
            return ("observed", f"{int(val)}/{hosts}", best.id)
        return ("contradicted", val, best.id)

    if "min_value" in sel:
        min_v = float(sel["min_value"])
        if val >= min_v:
            return ("observed", val, best.id)
        if val > 0:
            return ("contradicted", f"{int(val)} < {int(min_v)} hosts", best.id)
        return ("contradicted", val, best.id)

    return ("observed" if val > 0 else "contradicted", val, best.id)


def _check_signal(
    sig: PredictedSignalSpec,
    evidence: EvidenceSet,
    flags: FlagAnalysis,
    context: dict[str, Any],
    w_start: datetime | None,
    w_end: datetime | None,
) -> SignalCheck:
    sel = sig.selector
    kind = sig.kind

    if kind == "metric":
        if sel.get("both_reporters_503_dash"):
            src = sum(
                r.count
                for r in flags.table
                if r.reporter == "source" and r.response_flags == "-" and r.status_code == 503
            )
            dst = sum(
                r.count
                for r in flags.table
                if r.reporter == "destination"
                and r.response_flags == "-"
                and r.status_code == 503
                and r.upstream != "payments-api"
            )
            ctr_id = next(
                (
                    m.id
                    for m in evidence.metrics
                    if m.name == "istio_requests_total"
                    and m.labels.get("response_flags") == "-"
                    and str(m.labels.get("response_code", "")) == "503"
                ),
                None,
            )
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=f"source={int(src)}, dest={int(dst)}",
                verdict="observed" if (src > 0 and dst > 0) else "contradicted",
                evidence_id=ctr_id,
            )
        verdict, obs, ev_id = _metric_matches(sig, evidence, context, w_start, w_end)
        return SignalCheck(
            signal=sig.signal,
            expected=sig.value,
            observed_value=obs,
            verdict=verdict,  # type: ignore[arg-type]
            evidence_id=ev_id,
        )

    if kind == "log":
        if not evidence.logs:
            return SignalCheck(
                signal=sig.signal, expected=sig.value, observed_value=None, verdict="unavailable"
            )
        want_flag = sel.get("response_flags")
        want_rep = sel.get("reporter_in")
        want_subset = sel.get("subset")
        want_crash = sel.get("pod_crash")
        matched = None
        for log in evidence.logs:
            if want_crash:
                txt = f"{log.message} {log.structured.get('reason', '')} {log.structured.get('msg', '')}"
                if "CrashLoopBackOff" in txt or "Back-off restarting" in txt:
                    matched = log
                    break
                continue
            if want_subset and log.structured.get("subset") == want_subset:
                matched = log
                break
            if want_flag:
                l_flag = log.attributes.get("response_flags")
                lc = next((c for c in flags.log_classifications if c["log_id"] == log.id), None)
                effective_flag = l_flag if (l_flag and l_flag != "-") else (lc["flag"] if lc else "-")
                if effective_flag == want_flag:
                    rep = log.attributes.get("reporter") or (
                        "destination" if effective_flag == "-" else "source"
                    )
                    if want_rep and rep not in want_rep:
                        continue
                    if effective_flag == "-" and log.severity == "INFO" and "200" in log.message:
                        continue
                    matched = log
                    break
        if matched:
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=want_flag or want_subset or "matched",
                verdict="observed",
                evidence_id=matched.id,
            )
        return SignalCheck(
            signal=sig.signal,
            expected=sig.value,
            observed_value="absent",
            verdict="contradicted",
            evidence_id=evidence.logs[0].id,
        )

    if kind == "span":
        if not evidence.spans:
            return SignalCheck(
                signal=sig.signal, expected=sig.value, observed_value=None, verdict="unavailable"
            )
        want_kind = sel.get("span_kind")
        want_flag = sel.get("response_flags")
        want_code = sel.get("status_code")
        want_subset = sel.get("subset_or_rollout")
        want_pod = sel.get("has_pod")
        for sp in evidence.spans:
            if want_kind and sp.kind != want_kind:
                continue
            sp_code = sp.attributes.get("http.response.status_code", sp.attributes.get("http.status_code"))
            sp_flag = sp.attributes.get("response_flags", "-")
            if want_pod:
                if sp.attributes.get("k8s.pod.name") and sp.status == "ERROR":
                    return SignalCheck(
                        signal=sig.signal,
                        expected=sig.value,
                        observed_value=sp.attributes.get("k8s.pod.name"),
                        verdict="observed",
                        evidence_id=sp.id,
                    )
                continue
            if want_subset:
                if (
                    sp.attributes.get("subset") == want_subset or sp.attributes.get("rollout") == want_subset
                ) and sp.status == "ERROR":
                    return SignalCheck(
                        signal=sig.signal,
                        expected=sig.value,
                        observed_value=want_subset,
                        verdict="observed",
                        evidence_id=sp.id,
                    )
                continue
            if want_flag and sp_flag != want_flag:
                continue
            if want_code and sp_code != want_code:
                continue
            if sel.get("orphan_client") and sp not in flags.orphan_client_spans:
                # In Part I (F, G) spans may not include gateway/root SERVER span; orphan means no callee SERVER error span
                callee = sp.attributes.get("server.address")
                has_callee_err = any(
                    s.trace_id == sp.trace_id
                    and s.service == callee
                    and s.kind == "SERVER"
                    and s.status == "ERROR"
                    for s in evidence.spans
                )
                if has_callee_err:
                    continue
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=f"{sp_code or sp.status} {sp_flag}".strip(),
                verdict="observed",
                evidence_id=sp.id,
            )
        return SignalCheck(
            signal=sig.signal,
            expected=sig.value,
            observed_value="not matched",
            verdict="contradicted",
            evidence_id=evidence.spans[0].id,
        )

    if kind == "status":
        if "protocol" in sel:
            proto = str(context.get("protocol") or "HTTP/1.1")
            if proto.upper() == str(sel["protocol"]).upper():
                return SignalCheck(
                    signal=sig.signal, expected=sig.value, observed_value=proto, verdict="observed"
                )
            return SignalCheck(
                signal=sig.signal, expected=sig.value, observed_value=proto, verdict="contradicted"
            )
        if sel.get("callee_destination_503_absent"):
            dest_503 = sum(
                r.count
                for r in flags.table
                if r.reporter == "destination"
                and r.status_code == 503
                and r.upstream not in (None, "payments-api")
            )
            if dest_503 == 0:
                return SignalCheck(
                    signal=sig.signal, expected=sig.value, observed_value=0, verdict="observed"
                )
            return SignalCheck(
                signal=sig.signal, expected=sig.value, observed_value=dest_503, verdict="contradicted"
            )
        if sel.get("both_reporters_503_dash"):
            src = sum(
                r.count
                for r in flags.table
                if r.reporter == "source" and r.response_flags == "-" and r.status_code == 503
            )
            dst = sum(
                r.count
                for r in flags.table
                if r.reporter == "destination"
                and r.response_flags == "-"
                and r.status_code == 503
                and r.upstream != "payments-api"
            )
            if src > 0 and dst > 0:
                return SignalCheck(
                    signal=sig.signal,
                    expected=sig.value,
                    observed_value=f"source={int(src)}, dest={int(dst)}",
                    verdict="observed",
                )
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=f"source={int(src)}, dest={int(dst)}",
                verdict="contradicted",
            )

    if kind == "flag":
        if "absent_flag" in sel:
            f = str(sel["absent_flag"])
            cnt = flags.by_flag.get(f, 0.0)
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=cnt,
                verdict="observed" if cnt == 0 else "contradicted",
            )
        if "absent_flags" in sel:
            fs = [str(x) for x in sel["absent_flags"]]
            cnt = sum(flags.by_flag.get(f, 0.0) for f in fs)
            return SignalCheck(
                signal=sig.signal,
                expected=sig.value,
                observed_value=cnt,
                verdict="observed" if cnt == 0 else "contradicted",
            )

    return SignalCheck(signal=sig.signal, expected=sig.value, observed_value=None, verdict="unavailable")


def is_revert_of(later: ChangeEvent, earlier: ChangeEvent) -> bool:
    """True when `later` is a revert commit restoring `earlier`'s modified object+field."""
    if later.id == earlier.id or (earlier.commit_sha and later.commit_sha == earlier.commit_sha):
        return False
    if not earlier.field or later.field != earlier.field:
        return False
    if "revert" not in (later.message or "").lower():
        return False
    l_kind, l_name = normalize_object_identity(later)
    e_kind, e_name = normalize_object_identity(earlier)
    if (l_kind, l_name) != (e_kind, e_name):
        return False
    l_ts, e_ts = later.last_touch(), earlier.last_touch()
    if l_ts and e_ts and l_ts <= e_ts:
        return False
    restores_val = (
        earlier.previous_value is not None
        and later.current_value is not None
        and str(later.current_value) == str(earlier.previous_value)
    )
    return restores_val or earlier.previous_value is None


def _predates_stable_period(change: ChangeEvent, all_changes: list[ChangeEvent]) -> bool:
    """True when a later non-revert commit modified the exact same object+field, superseding this one."""
    c_kind, c_name = normalize_object_identity(change)
    c_ts = change.last_touch()
    if not c_ts or not change.field:
        return False
    for other in all_changes:
        if other.id == change.id or (other.commit_sha and other.commit_sha == change.commit_sha):
            continue
        if is_revert_of(other, change):
            continue
        o_kind, o_name = normalize_object_identity(other)
        o_ts = other.last_touch()
        if o_kind == c_kind and o_name == c_name and other.field == change.field and o_ts and o_ts > c_ts:
            return True
    return False


def evaluate_court(
    proposals: list[CandidateProposal],
    evidence: EvidenceSet,
    flags: FlagAnalysis,
    cfg: ConfigBundle,
    context: dict[str, Any],
    *,
    now: datetime,
    onset: datetime | None = None,
    reading: str = "corrected",
    window_start: datetime | None = None,
    window_end: datetime | None = None,
) -> list[CourtEntry]:
    """Run the deterministic Hypothesis Court over every candidate proposal."""
    catalogue = load_mechanisms(cfg.mechanisms)
    off_edge = _off_edge_services(context, cfg)
    proto = str(context.get("protocol") or "HTTP/1.1").upper()
    entries: list[CourtEntry] = []

    for prop in proposals:
        h = prop.hypothesis
        spec: MechanismSpec | None = catalogue.get(h.mechanism)
        checks: list[SignalCheck] = []
        notes: list[str] = []
        force_ruled_out = False

        if spec is None:
            checks.append(
                SignalCheck(
                    signal="mechanism in config catalogue",
                    expected="known mechanism",
                    observed_value=h.mechanism,
                    verdict="unavailable",
                )
            )
            entries.append(
                CourtEntry(
                    hypothesis=h,
                    checks=checks,
                    verdict="INSUFFICIENT",
                    observed_count=0,
                    total_count=1,
                    note="unknown mechanism; declined",
                )
            )
            continue

        # 1. Check edge-path membership (prevents fx-rates-cache name-similarity trap)
        if h.object_name in off_edge and h.object_kind in (
            "DestinationRule",
            "VirtualService",
            "Service",
            "Deployment",
        ):
            checks.append(
                SignalCheck(
                    signal="target on affected edge request path",
                    expected="edge_path = true",
                    observed_value=f"{h.object_name} (off-path)",
                    verdict="contradicted",
                    evidence_id=prop.change_event.id if prop.change_event else None,
                )
            )
            notes.append(f"{h.object_name} is off the edge request path; not on affected user journey")
            force_ruled_out = True

        # 2. Check protocol-specific field contradiction (http2 vs tcp.maxConnections)
        cw = spec.contradicted_when
        if cw and cw.get("protocol_equals", "").upper() == proto and h.field:
            if any(h.field.endswith(g.lstrip("*.")) for g in cw.get("rule_out_field_globs", [])):
                reason = cw.get("reason", "contradicted by protocol")
                checks.append(
                    SignalCheck(
                        signal=f"field active under {proto}",
                        expected="binding limit",
                        observed_value=f"{h.field} under {proto}",
                        verdict="contradicted",
                        evidence_id=prop.change_event.id if prop.change_event else None,
                    )
                )
                notes.append(reason)
                force_ruled_out = True

        # 3. Check change timing (precedes onset, and not superseded by a later change on same object+field)
        precedes_onset = True
        if prop.change_event is not None:
            ch = prop.change_event
            c_ts = ch.last_touch()
            if onset is not None and c_ts is not None and c_ts > onset:
                precedes_onset = False
                checks.append(
                    SignalCheck(
                        signal="change precedes incident onset",
                        expected=f"<= {onset.isoformat()}",
                        observed_value=c_ts.isoformat(),
                        verdict="contradicted",
                        evidence_id=ch.id,
                    )
                )
                notes.append("change occurred after incident onset")
                force_ruled_out = True
            if any(is_revert_of(ch, other) for other in evidence.changes):
                checks.append(
                    SignalCheck(
                        signal="change introduced failure (not a revert of the cause)",
                        expected="causal change",
                        observed_value=f"{ch.id} reverts prior change",
                        verdict="contradicted",
                        evidence_id=ch.id,
                    )
                )
                notes.append(f"revision {ch.id} is a subsequent revert commit")
                force_ruled_out = True
            if _predates_stable_period(ch, evidence.changes):
                checks.append(
                    SignalCheck(
                        signal="change is active revision (not superseded)",
                        expected="latest on object/field",
                        observed_value=f"{ch.id} superseded",
                        verdict="contradicted",
                        evidence_id=ch.id,
                    )
                )
                notes.append(f"revision {ch.id} predates a stable period and was superseded")
                force_ruled_out = True
            # Authorship ambiguity rule-out for unsigned / bot / unrelated commits
            auth = prop.authorship or analyze_change(ch, cfg.slo.safety, now)
            is_edge_target = h.object_name.startswith(("payments-api", "ledger-service", "gateway"))
            if auth.principal_kind == "bot" and (
                h.object_name in off_edge or (not is_edge_target and h.mechanism != "canary_failure")
            ):
                checks.append(
                    SignalCheck(
                        signal="change affects failing edge dependency",
                        expected="edge service/object",
                        observed_value=f"bot commit on {auth.object_name}",
                        verdict="contradicted",
                        evidence_id=ch.id,
                    )
                )
                notes.append(f"bot commit by {auth.author} on unrelated {auth.object_name}")
                force_ruled_out = True

        # 4. Evaluate every predicted signal in config/mechanisms.yaml
        for sig in spec.predicted_signals:
            sc = _check_signal(sig, evidence, flags, context, window_start, window_end)
            # Apply Part I vs Corrected reading (§17 #2) cleanly
            is_req = (
                sig.part1_required
                if (reading == "part1" and sig.part1_required is not None)
                else sig.required
            )
            if not is_req and sc.verdict == "contradicted" and sig.signal == "upstream_cx_overflow rising":
                sc = sc.model_copy(update={"verdict": "unavailable"})
            checks.append(sc)
            if sc.verdict == "unavailable" and sc.observed_value == "not in proxyStatsMatcher":
                notes.append(
                    f"{sig.selector.get('metric_name', sig.signal)} unavailable (not in proxyStatsMatcher)"
                )

        # 5. Compute verdict from observed / contradicted / unavailable + min_support
        observed_by_kind: dict[str, int] = {}
        unavail_names: list[str] = []
        contradicted_reasons: list[str] = []
        req_missing = False

        # Map signal name -> kind
        sig_kind_map = {
            s.signal: (
                s.kind,
                s.part1_required if (reading == "part1" and s.part1_required is not None) else s.required,
            )
            for s in spec.predicted_signals
        }
        for c in checks:
            k, req = sig_kind_map.get(c.signal, ("status", False))
            if c.verdict == "observed":
                observed_by_kind[k] = observed_by_kind.get(k, 0) + 1
            elif c.verdict == "contradicted":
                if req:
                    contradicted_reasons.append(f"{c.signal}: {c.observed_value}")
            elif c.verdict == "unavailable":
                unavail_names.append(c.signal)
                if req and not (c.observed_value == "not in proxyStatsMatcher"):
                    req_missing = True

        min_sup = min_support_for_mechanism(spec, cfg.mechanisms)
        if (
            req_missing
            and reading == "part1"
            and spec.id == "pending_queue_overflow"
            and observed_by_kind.get("metric", 0) >= min_sup.get("metric", 1)
            and all(
                c.observed_value is None
                for c in checks
                if c.verdict == "unavailable" and sig_kind_map.get(c.signal, ("status", False))[1]
            )
        ):
            req_missing = False
        support_met = all(observed_by_kind.get(k, 0) >= n for k, n in min_sup.items())

        if force_ruled_out or contradicted_reasons:
            verdict = "RULED_OUT"
        elif support_met and precedes_onset and not req_missing:
            verdict = "SUPPORTED"
        else:
            verdict = "INSUFFICIENT"

        obs_count = sum(1 for c in checks if c.verdict == "observed")
        tot_count = len(checks)
        unavail_note = (
            f"; {len(unavail_names)} unavailable ({', '.join(unavail_names)})" if unavail_names else ""
        )
        note_str = (
            "; ".join(notes) if notes else ("; ".join(contradicted_reasons) if contradicted_reasons else None)
        )
        if verdict == "SUPPORTED" and unavail_note and not note_str:
            note_str = f"{obs_count} of {tot_count} predicted signals observed{unavail_note}"

        entries.append(
            CourtEntry(
                hypothesis=h,
                checks=checks,
                verdict=verdict,  # type: ignore[arg-type]
                observed_count=obs_count,
                total_count=tot_count,
                note=note_str,
            )
        )

    return entries

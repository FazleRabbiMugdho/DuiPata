"""Universal fixture loader. Files are resolved ONLY through the three index.json files (never by guessing names).

`root` may be a reseeded copy (data/fixtures-seed-<n>) with the same layout. Source files are never mutated.
No record id, SHA, author or scenario letter is assumed anywhere: everything comes from the files being read.
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

from core.models.telemetry import (
    ChangeEvent,
    LogLine,
    MetricPoint,
    MetricSeries,
    RequestObservation,
    TraceSpan,
)

from . import acl
from .bundle import FixtureContext, FixtureService, FixtureWindow, ScenarioBundle

Reading = Literal["corrected", "part1"]
AGENTIC_FILE = (
    "agentic/llm-faults.json"  # the agentic folder has no index.json; this one path is fixed by the statement
)
_CACHE: dict[tuple, ScenarioBundle] = {}


class FixtureNotFound(LookupError):
    def __init__(self, scenario: str, options: list[str]) -> None:
        super().__init__(f"unknown scenario '{scenario}'. Known: {', '.join(options)}")
        self.scenario, self.options = scenario, options


REPO_ROOT = Path(__file__).resolve().parents[3]


def default_root() -> Path:
    """FIXTURES_DIR, resolved against the working directory first and the repository root second."""
    p = Path(os.environ.get("FIXTURES_DIR", "hackathon-materials/fixtures"))
    return p if p.is_absolute() or p.exists() else REPO_ROOT / p


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def index_entries(root: Path) -> dict[str, dict[str, Any]]:
    """{'part1': {...}, 'corrected': {...}, 'advanced': {...}, 'variants': {...}} keyed by scenario or variant id."""
    part1 = {s["id"]: s for s in _read(root / "index.json")["scenarios"]}
    corrected = {s["id"]: s for s in _read(root / "corrected" / "index.json")["scenarios"]}
    adv = _read(root / "advanced" / "index.json")
    return {
        "part1": part1,
        "corrected": corrected,
        "advanced": {s["id"]: s for s in adv["scenarios"]},
        "variants": {v["id"]: v for v in adv.get("variants", [])},
    }


def list_available(root: Path | None = None) -> list[dict[str, str]]:
    """Every loadable scenario, for GET /scenarios (Track 4)."""
    root = Path(root or default_root())
    e = index_entries(root)
    out = [{"id": i, "title": s["title"], "kind": "part1"} for i, s in e["part1"].items()]
    out += [{"id": i, "title": s["title"], "kind": "advanced"} for i, s in e["advanced"].items()]
    out.append({"id": "R", "title": "LLM guardrail faults", "kind": "agentic"})
    out += [{"id": i, "title": v["title"], "kind": "variant"} for i, v in e["variants"].items()]
    return out


def _mtimes(paths: list[Path]) -> tuple:
    return tuple((str(p), p.stat().st_mtime_ns) for p in paths)


def load_bundle(
    scenario: str, reading: Reading = "corrected", variant: str | None = None, root: Path | str | None = None
) -> ScenarioBundle:
    root = Path(root) if root is not None else default_root()
    entries = index_entries(root)
    sid = variant or scenario
    if sid.upper() in entries["part1"] or sid.upper() in entries["advanced"] or sid.upper() == "R":
        sid = sid.upper()

    if sid in entries["variants"]:
        f = root / "advanced" / entries["variants"][sid]["file"]
        kind = "variant"
    elif sid in entries["part1"]:
        kind = "part1"
        f = (
            root
            / ("corrected" if reading == "corrected" else "")
            / entries["corrected" if reading == "corrected" else "part1"][sid]["file"]
        )
    elif sid in entries["advanced"]:
        f, kind = root / "advanced" / entries["advanced"][sid]["file"], "advanced"
    elif sid == "R":
        f, kind = root / AGENTIC_FILE, "agentic"
    else:
        known = [*entries["part1"], *entries["advanced"], "R", *entries["variants"]]
        raise FixtureNotFound(scenario, known)

    deps = [f]
    if kind == "agentic":
        deps.append(root / "corrected" / entries["corrected"]["A"]["file"])
    key = (str(root.resolve()), sid, reading if kind == "part1" else None, _mtimes(deps))
    if key in _CACHE:
        return _CACHE[key]
    if kind == "agentic":
        faults = _read(f)
        base = _build_part1(_read(deps[1]), "A", "corrected", deps[1])
        bundle = base.model_copy(
            update={
                "kind": "agentic",
                "scenario": "R",
                "title": "LLM guardrail faults",
                "llm_faults": faults,
                "source_file": str(f),
            }
        )
    elif kind == "part1":
        bundle = _build_part1(_read(f), sid, reading, f)
    else:
        bundle = _build_advanced(_read(f), sid, kind, f)
    _CACHE[key] = bundle
    return bundle


def clear_cache() -> None:
    _CACHE.clear()


# ---- Part I (compact) -----------------------------------------------------------------------------------
def _context(raw: dict[str, Any]) -> FixtureContext:
    known = set(FixtureContext.model_fields) - {"extra"}
    data = {k: v for k, v in raw.items() if k in known}
    if "decision_time" in data:
        data["decision_time"] = acl.parse_ts(data["decision_time"])
    if "services" in data:
        data["services"] = [
            FixtureService(**{k: s.get(k) for k in ("id", "owner", "edge_path") if k in s})
            for s in data["services"]
        ]
    return FixtureContext(**data, extra={k: v for k, v in raw.items() if k not in known})


def _as_list(x: Any) -> list[str]:
    return [] if x is None else ([x] if isinstance(x, str) else list(x))


def _build_part1(d: dict[str, Any], sid: str, reading: Reading, path: Path) -> ScenarioBundle:
    w = d["window"]
    start, end = acl.parse_ts(w["start"]), acl.parse_ts(w["end"])
    cols = d["request_observations"]["columns"]
    rows = d["request_observations"]["rows"]
    reqs: list[RequestObservation] = []
    for n, row in enumerate(rows, start=1):
        rec = dict(zip(cols, row, strict=True))
        off = rec.pop("timestamp")
        notes: list[str] = []
        svc = acl.rewrite_service(rec.get("service"), notes) or "payments-api"
        rec["service"] = svc
        reqs.append(
            RequestObservation(
                id=f"REQ-{n:05d}",
                timestamp=start + timedelta(seconds=off),
                raw_ts=f"+{off}s",
                acl_notes=notes,
                **rec,
            )
        )
    metrics = [
        MetricSeries(
            id=m["id"],
            name=m["name"],
            labels={k: str(v) for k, v in m.get("labels", {}).items()},
            type="counter",
            points=[MetricPoint(ts=acl.parse_ts(m["window_end"]), value=m["value"])],
            window_start=acl.parse_ts(m["window_start"]),
            window_end=acl.parse_ts(m["window_end"]),
        )
        for m in d.get("metric_series", [])
    ]
    logs = [_part1_log(x) for x in d.get("log_lines", [])]
    spans = [_part1_span(x) for x in d.get("trace_spans", [])]
    changes = [_part1_change(x) for x in d.get("config_revisions", [])]
    return ScenarioBundle(
        kind="part1",
        scenario=d.get("scenario", sid),
        title=d.get("title", ""),
        reading=reading,
        corrections=_as_list(d.get("corrections")),
        errata=_as_list(d.get("errata")),
        source_file=str(path),
        window=FixtureWindow(start=start, end=end, rps=w.get("requests_per_second")),
        context=_context(d.get("context", {})),
        requests=reqs,
        metric_series=metrics,
        log_lines=logs,
        trace_spans=spans,
        change_events=changes,
    )


def _part1_log(x: dict[str, Any]) -> LogLine:
    notes: list[str] = []
    attrs = {
        k: v for k, v in x.items() if k not in ("id", "timestamp", "service", "level", "message", "trace_id")
    }
    structured = acl.parse_log_message(x.get("message", ""))
    if structured.get("upstream"):
        attrs["upstream_service"] = acl.rewrite_service(structured["upstream"], notes, "upstream")
    if attrs.get("upstream_cluster"):
        attrs["upstream_service"] = acl.rewrite_service(attrs["upstream_cluster"], notes, "upstream_cluster")
    return LogLine(
        id=x["id"],
        timestamp=acl.parse_ts(x["timestamp"]),
        raw_ts=x["timestamp"],
        service=acl.rewrite_service(x["service"], notes) or x["service"],
        severity=str(x.get("level", "info")).upper(),
        message=x.get("message", ""),
        trace_id=x.get("trace_id"),
        attributes=attrs,
        structured=structured,
        acl_notes=notes,
    )


def _part1_span(x: dict[str, Any]) -> TraceSpan:
    notes: list[str] = []
    return TraceSpan(
        id=x["id"],
        trace_id=x["trace_id"],
        span_id=x["span_id"],
        parent_span_id=x.get("parent_span_id"),
        service=acl.rewrite_service(x["service"], notes) or x["service"],
        kind=x.get("span_kind", "INTERNAL"),
        status=x.get("status_code", "UNSET"),
        attributes=acl.span_attributes(x.get("attributes", {}), notes),
        acl_notes=notes,
    )


def _dt(x: Any):
    return acl.parse_ts(x) if x else None


def _part1_change(x: dict[str, Any]) -> ChangeEvent:
    base = {k: v for k, v in x.items() if k not in ("committed_at", "merged_at", "synced_at", "repository")}
    return ChangeEvent(
        source="git",
        repository=x.get("repository"),
        committed_at=_dt(x.get("committed_at")),
        merged_at=_dt(x.get("merged_at")),
        synced_at=_dt(x.get("synced_at")),
        **base,
    )


# ---- Part II (advanced, variants) -----------------------------------------------------------------------
def _build_advanced(d: dict[str, Any], sid: str, kind: str, path: Path) -> ScenarioBundle:
    w = d["window"]
    start, end = acl.parse_ts(w["start"]), acl.parse_ts(w["end"])
    step = int(w.get("step_seconds", 60))
    counters: list[MetricSeries] = []
    for i, c in enumerate(d.get("counters", []), start=1):
        notes: list[str] = []
        labels = {k: str(v) for k, v in c.get("labels", {}).items()}
        if "destination_service" in labels:
            labels["destination_service"] = (
                acl.rewrite_service(labels["destination_service"], notes, "destination_service") or ""
            )
        counters.append(
            MetricSeries(
                id=f"CTR-{i:03d}",
                name=c["name"],
                labels=labels,
                type=c.get("type", "counter"),
                acl_notes=notes,
                points=[
                    MetricPoint(ts=start + timedelta(seconds=step * n), value=v)
                    for n, v in enumerate(c["values"])
                ],
                window_start=start,
                window_end=end,
            )
        )
    otlp = d.get("otlp", {})
    raw_changes = [_advanced_change(e, n) for n, e in enumerate(d.get("change_events", []), start=1)]
    seen_change_ids: set[str] = set()
    unique_changes: list[ChangeEvent] = []
    for idx_c, ch in enumerate(raw_changes, start=1):
        cid = ch.id
        if cid in seen_change_ids:
            ch = ch.model_copy(update={"id": f"{cid}-f{idx_c}"})
        seen_change_ids.add(ch.id)
        unique_changes.append(ch)
    return ScenarioBundle(
        kind=kind,
        scenario=d.get("scenario", sid),
        title=d.get("title", ""),
        source_file=str(path),
        notes=_as_list(d.get("notes")),
        window=FixtureWindow(start=start, end=end, step_seconds=step, points=w.get("points")),
        context=_context(d.get("context", {})),
        counters=counters,
        trace_spans=[TraceSpan(**s) for s in acl.flatten_spans(otlp.get("traces", {}))],
        log_lines=[LogLine(**x) for x in acl.flatten_logs(otlp.get("logs", {}))],
        change_events=unique_changes,
    )


def _split_resource(res: str) -> tuple[str | None, str | None]:
    kind, _, name = res.partition("/")
    return (kind or None, name or None) if name else (None, res)


def _advanced_change(e: dict[str, Any], n: int) -> ChangeEvent:
    src, at = e["source"], acl.parse_ts(e["at"])
    raw_at = e["at"]
    extra = {k: v for k, v in e.items() if k not in ("source", "at")}
    if src == "git":
        return ChangeEvent(
            id=e["sha"],
            source="git",
            repository=e.get("repo"),
            path=e.get("path"),
            field=e.get("field"),
            previous_value=e.get("previous"),
            current_value=e.get("current"),
            commit_sha=e["sha"],
            author=e.get("author"),
            merged_by=e.get("merged_by"),
            signed=e.get("signed"),
            squash=e.get("squash"),
            is_emergency=bool(e.get("is_emergency", False)),
            change_record=e.get("change_record"),
            message=e.get("message", ""),
            committed_at=at,
            raw_at=raw_at,
        )
    if src == "gitops":
        return ChangeEvent(
            id=f"GITOPS-{n:03d}",
            source="gitops",
            object_kind=e.get("kind") or "Application",
            object_name=e.get("name") or e.get("app"),
            commit_sha=e.get("revision"),
            synced_at=at,
            message=f"{e.get('event', '')} {e.get('result', '')}".strip(),
            raw_at=raw_at,
            **{
                k: extra[k]
                for k in ("controller", "app", "event", "initiated_by", "result", "image", "reason")
                if k in extra
            },
        )
    if src == "k8s_audit":
        kind, name = _split_resource(e.get("resource", ""))
        return ChangeEvent(
            id=f"K8S-{n:03d}",
            source="k8s_audit",
            object_kind=kind,
            object_name=name,
            field=e.get("field"),
            previous_value=e.get("previous"),
            current_value=e.get("value"),
            author=e.get("user"),
            committed_at=at,
            message=f"{e.get('verb', '')} {e.get('resource', '')} {e.get('note', '')}".strip(),
            raw_at=raw_at,
            **{k: extra[k] for k in ("verb", "user_agent") if k in extra},
        )
    if src == "feature_flag":
        return ChangeEvent(
            id=f"FLAG-{n:03d}",
            source="feature_flag",
            object_kind="feature_flag",
            object_name=e.get("flag"),
            previous_value=e.get("previous"),
            current_value=e.get("current"),
            author=e.get("actor"),
            committed_at=at,
            message=f"{e.get('flag', '')}: {e.get('previous')} -> {e.get('current')}",
            raw_at=raw_at,
            provider=e.get("provider"),
        )
    raise ValueError(f"unknown change source: {src}")

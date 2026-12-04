"""Track 1 service layer for the API: the active SLO config, run resolution and recompute. No HTTP types in here."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

import yaml

import wiring
from adapters.fixtures.loader import load_bundle
from core.collect.ingest import ingest
from core.config import ConfigBundle, with_slo
from core.events import make_event
from core.models.errors import NotFound, ValidationFailed
from core.models.ids import new_run_id
from core.observe.stage import observe_run
from core.ports.types import FixtureQuery

_CACHE: dict[str, ConfigBundle] = {}


def active_config(app: wiring.App) -> ConfigBundle:
    """The config every instance agrees on: a saved slo.yaml lives in the database, so api1 and api2 never diverge."""
    st = app.ports.audit_store.platform_state_get("slo_active")
    if not st or st["snapshot"] == app.config.snapshots["slo"].id:
        return app.config
    if st["snapshot"] not in _CACHE:
        _CACHE[st["snapshot"]] = with_slo(app.config, st["yaml"])
    return _CACHE[st["snapshot"]]


def latest_run(store: Any) -> str | None:
    return store.platform_state_get("latest_run")


def run_meta(store: Any, run_id: str) -> dict[str, Any]:
    m = store.platform_state_get(f"run_meta:{run_id}")
    if not m:
        raise NotFound(f"run {run_id} not found", kind="run", id=run_id)
    return m


def resolve_run(store: Any, run_id: str | None, reading: str | None) -> str:
    """The run to compute from. A different reading of the same scenario is collected once and reused."""
    rid = run_id or latest_run(store)
    if not rid:
        raise NotFound("no run has been replayed yet", kind="run", id=None)
    meta = run_meta(store, rid)
    if not reading or meta.get("reading") in (reading, "n/a") or meta.get("kind") != "part1":
        return rid
    key = f"reading_run:{meta['scenario']}:{reading}"
    other = store.platform_state_get(key)
    if not other:
        other = new_run_id()
        ingest(store, other, load_bundle(meta["scenario"], reading))
        store.platform_state_set(key, other)
        store.platform_state_set(
            "latest_run", rid
        )  # collecting a comparison reading must not change "latest"
    return other


def compute(app: wiring.App, run_id: str, **kw: Any):
    cfg = active_config(app)
    return observe_run(
        store=app.ports.audit_store, metrics=app.ports.metrics, cfg=cfg, run_id=run_id, **kw
    ), cfg


def save_slo(
    app: wiring.App, yaml_text: str, actor: str, role: str, config_dir: Path | None = None
) -> dict[str, Any]:
    """Validate, persist, and recompute every open incident from stored rows. Nothing is re-ingested."""
    cfg = with_slo(app.config, yaml_text)  # raises on a bad document: nothing is saved
    store = app.ports.audit_store
    snap = cfg.snapshots["slo"]
    store.snapshot_put(snap.id, snap.sha256, "slo", yaml_text, actor)
    store.platform_state_set("slo_active", {"snapshot": snap.id, "yaml": yaml_text, "by": actor})
    _CACHE[snap.id] = cfg
    try:  # best effort: the file keeps `git diff` honest on the machine that edited it
        target = (config_dir or wiring.config_dir()) / "slo.yaml"
        tmp = target.with_suffix(".yaml.tmp")
        tmp.write_text(yaml_text, encoding="utf-8")
        tmp.replace(target)
    except OSError:
        pass
    ev = make_event(
        "config_snapshot_loaded",
        "platform",
        {"kind": "slo", "snapshot": snap.id, "run_id": None, "note": "slo.yaml saved"},
        actor=actor,
        role=role,
        decision_source="human_confirmed",
        config_snapshot_id=cfg.snapshot_id,
    )
    store.append("platform", [ev], expected_seq=store.last_seq("platform"))
    recomputed: list[str] = []
    for row in store.projection("incidents"):
        if row["status"] == "RESOLVED":
            continue
        obs = observe_run(store=store, metrics=app.ports.metrics, cfg=cfg, run_id=row["run_id"])
        stream = f"incident:{row['id']}"
        e = make_event(
            "indicator_computed",
            stream,
            {
                "incident_id": row["id"],
                "run_id": row["run_id"],
                "sli": obs.sli.model_dump(mode="json"),
                "gaps": obs.gaps,
                "note": f"recomputed with {snap.id}",
            },
            actor=actor,
            role=role,
            decision_source="rule_decided",
            config_snapshot_id=cfg.snapshot_id,
        )
        store.append(stream, [e], expected_seq=store.last_seq(stream))
        recomputed.append(row["id"])
    return {"snapshot_id": cfg.snapshot_id, "slo_snapshot_id": snap.id, "recomputed_incidents": recomputed}


def parse_yaml(text: str) -> dict[str, Any]:
    return yaml.safe_load(text) or {}


_PROM = re.compile(r"^sum\(\s*([A-Za-z_:][\w:]*)\s*\{([^}]*)\}\s*\)")
_PAIR = re.compile(r'([\w.]+)\s*=\s*"([^"]*)"')


def parse_query_text(text: str) -> dict[str, Any]:
    """Accepts what the platform itself prints, so a query from an evidence link runs as shown:
    PromQL  sum(name{a="b",c=""})[5m]      LogQL  {service="x"} | response_flags="UO"
    TraceQL { resource.service.name="x" && status=error }      or key=value pairs, or a JSON object."""
    import json

    text = text.strip()
    m = _PROM.match(text)
    if m:
        pairs = _PAIR.findall(m.group(2))
        return {
            "name": m.group(1),
            "labels": {k: v for k, v in pairs if v},
            "absent_labels": [k for k, v in pairs if not v],
        }
    if text.startswith("{"):
        try:
            return json.loads(text)
        except ValueError:
            pass
        pairs = dict(_PAIR.findall(text))
        out: dict[str, Any] = {}
        if "resource.service.name" in pairs:
            out["service"] = pairs["resource.service.name"]
        for k in ("service", "trace_id", "response_flags"):
            if k in pairs:
                out[k] = pairs[k]
        for k, v in re.findall(r"\b(status|kind)=(\w+)", text):
            out[k] = v.upper()
        if out:
            return out
        raise ValidationFailed("cannot read that query", field="query")
    f: dict[str, Any] = {}
    for part in text.split():
        if "=" not in part:
            raise ValidationFailed(
                f"cannot read '{part}': use key=value pairs, for example name=http_requests_total",
                field="query",
            )
        k, v = part.split("=", 1)
        if k.startswith("label."):
            f.setdefault("labels", {})[k[6:]] = v
        else:
            f[k] = v
    return f


def telemetry_query(app: wiring.App, body: Any) -> dict[str, Any]:
    """Run one query through a port and say exactly what ran. Fixture adapters take key=value filters, live ones take QL text."""
    from datetime import datetime, timedelta, timezone

    store = app.ports.audit_store
    rid = body.run_id or latest_run(store)
    if not rid:
        raise NotFound("no run has been replayed yet", kind="run", id=None)
    meta = run_meta(store, rid)
    start = body.start or datetime.fromisoformat(meta["window_start"])
    end = body.end or datetime.fromisoformat(meta["window_end"])
    filters = {**parse_query_text(body.query), "run_id": rid}
    fq = FixtureQuery(kind={"metrics": "metric", "logs": "log", "traces": "span"}[body.port], filters=filters)
    t0 = time.perf_counter()
    port = {"metrics": app.ports.metrics, "logs": app.ports.logs, "traces": app.ports.traces}[body.port]
    if body.port == "metrics":
        res = port.query(fq, start, end)
        rows = [s.model_dump(mode="json") for s in res.series]
    elif body.port == "logs":
        res = port.query(fq, start, end)
        rows = [x.model_dump(mode="json") for x in res.lines]
    else:
        res = port.search(fq, start, end)
        rows = [x.model_dump(mode="json") for x in res.spans]
    ms = int((time.perf_counter() - t0) * 1000)
    _ = (timezone, timedelta)
    return {
        "run_id": rid,
        "port": body.port,
        "query_text": res.query,
        "rows": rows,
        "count": len(rows),
        "duration_ms": ms,
        "evidence_label": "measured",
    }


def sources(app: wiring.App) -> list[Any]:
    """Per-source status from the periodic health task. A fixture source is always OK; a live one shows what the probe saw."""
    from datetime import datetime

    from core.models.platform import SourceStatus

    store = app.ports.audit_store
    names = ["metrics", "logs", "traces", "changes"]
    extra = [
        k.removeprefix("source_status:")
        for k in store.platform_state_prefix("source_status:")
        if k.removeprefix("source_status:") not in names
    ]
    out = []
    for name in [*names, *extra]:
        st = store.platform_state_get(f"source_status:{name}") or {}
        since = datetime.fromisoformat(st["since"]) if st.get("since") else None
        gaps = [st["label"]] if st.get("label") else []
        out.append(
            SourceStatus(
                name=name,
                status=st.get("status", "OK"),
                since=since,
                detail=st.get("detail") or f"{app.choices.get(name, 'collector')} adapter",
                gaps=gaps,
            )
        )
    return out


_OBS_CACHE: dict[tuple[str, str], Any] = {}


def compute_cached(app: wiring.App, run_id: str):  # noqa: ANN201
    """observe_run for the default view, cached by (run, config snapshot): metrics scrapes must stay cheap on a 72 h run."""
    cfg = active_config(app)
    key = (run_id, cfg.snapshot_id)
    if key not in _OBS_CACHE:
        if len(_OBS_CACHE) > 8:
            _OBS_CACHE.clear()
        _OBS_CACHE[key] = (
            observe_run(store=app.ports.audit_store, metrics=app.ports.metrics, cfg=cfg, run_id=run_id),
            cfg,
        )
    return _OBS_CACHE[key]

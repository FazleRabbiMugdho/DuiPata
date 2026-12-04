"""Track 1 service layer for the API: the active SLO config, run resolution and recompute. No HTTP types in here."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

import wiring
from adapters.fixtures.loader import load_bundle
from core.collect.ingest import ingest
from core.config import ConfigBundle, with_slo
from core.events import make_event
from core.models.errors import NotFound
from core.models.ids import new_run_id
from core.observe.stage import observe_run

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

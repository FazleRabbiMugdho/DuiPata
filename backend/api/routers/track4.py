"""Track 4: operator command center, scenario/variant runner and config-only adapter swap (S1, S2, S10)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from fastapi import APIRouter, Depends

import wiring
from adapters.fixtures.loader import FixtureNotFound, default_root, index_entries, load_bundle
from core.config import AdaptersConfig, adapter_options
from core.models import AdapterChoice, AdapterMatrix, ScenarioInfo
from core.models.errors import Forbidden, NotFound, ValidationFailed
from worker.handlers_pipeline import execute_replay, request_replay

from ..deps import Caller, caller, require_permission
from ..schemas import AdaptersPut, FaultOut, ReplayIn, ReplayOut, ReseedIn

router = APIRouter()
TRACK = 4
REPO = Path(__file__).resolve().parents[3]
CASES = REPO / "hackathon-materials" / "tests" / "acceptance"

FAULT_COMMANDS: dict[str, list[str]] = {
    "collector_outage": ["bash", "infra/faults/collector_outage.sh", "90"],
    "kill_worker": ["docker", "compose", "-f", "infra/docker-compose.yml", "kill", "worker"],
    "kill_api1": ["docker", "compose", "-f", "infra/docker-compose.yml", "kill", "api1"],
    "split_sampler": [
        "docker",
        "compose",
        "-f",
        "infra/docker-compose.yml",
        "-f",
        "infra/faults/docker-compose.faults.yml",
        "--profile",
        "faults",
        "up",
        "-d",
        "otel-collector-b",
    ],
    "exemplars_off": [
        "docker",
        "compose",
        "-f",
        "infra/docker-compose.yml",
        "--profile",
        "exemplars",
        "stop",
        "prometheus-exemplars",
    ],
    "exemplars_on": [
        "docker",
        "compose",
        "-f",
        "infra/docker-compose.yml",
        "--profile",
        "exemplars",
        "up",
        "-d",
        "prometheus-exemplars",
    ],
}


def _cases(name: str) -> dict[str, dict[str, Any]]:
    path = CASES / name
    if not path.exists():
        return {}
    return {c["id"]: c for c in json.loads(path.read_text(encoding="utf-8")).get("cases", [])}


def _summary(case: dict[str, Any] | None, fallback: str) -> str:
    if not case:
        return fallback
    return case.get("expected") or " · ".join(case.get("expected_behaviour", [])[:2]) or fallback


def _scenario_info(entries: dict[str, dict[str, Any]]) -> list[ScenarioInfo]:
    """The catalogue is data-driven: every id, title and requirement comes from the fixture index files."""
    c1, c2 = _cases("cases-part1.json"), _cases("cases-part2.json")
    out: list[ScenarioInfo] = []
    for sid, s in entries["part1"].items():
        c = c1.get(sid, {})
        out.append(
            ScenarioInfo(
                id=sid,
                title=s["title"],
                kind="part1",
                readings=["corrected", "part1"],
                summary=_summary(c, s["title"]),
                expected={
                    "requirements": s.get("requirements", []),
                    "expected_behaviour": c.get("expected_behaviour", []),
                    "attribution": c.get("attribution"),
                    "severity": c.get("severity"),
                    "corrected": c.get("corrected"),
                },
            )
        )
    for sid, s in entries["advanced"].items():
        c = c2.get(sid, {})
        out.append(
            ScenarioInfo(
                id=sid,
                title=s["title"],
                kind="advanced",
                readings=["corrected"],
                summary=_summary(c, s["title"]),
                expected={
                    "setup": c.get("setup"),
                    "expected": c.get("expected"),
                    "change_sources": s.get("counts", {}).get("change_sources", []),
                },
            )
        )
    c = c2.get("R", {})
    out.append(
        ScenarioInfo(
            id="R",
            title="Faulty model",
            kind="agentic",
            readings=["corrected"],
            summary=_summary(
                c,
                "Malformed, invented, out-of-policy and repeated model output, each rejected by a named layer.",
            ),
            expected={"setup": c.get("setup"), "expected": c.get("expected")},
        )
    )
    for vid, v in entries["variants"].items():
        out.append(
            ScenarioInfo(
                id=vid,
                title=v["title"],
                kind="variant",
                readings=["corrected"],
                summary=v["title"],
                expected={"requirement": v.get("requirement")},
            )
        )
    return out


def _matrix(app: wiring.App) -> AdapterMatrix:
    options = adapter_options()
    choices = {**app.config.adapters.port_choices(), **app.choices}
    return AdapterMatrix(
        ports=[AdapterChoice(port=p, current=choices[p], options=opts) for p, opts in options.items()],
        endpoints=app.config.adapters.endpoints,
    )


def _incident_ids(app: wiring.App, run_id: str) -> list[str]:
    return [str(r["id"]) for r in app.ports.audit_store.projection("incidents") if r.get("run_id") == run_id]


def _replay(app: wiring.App, scenario: str, body: ReplayIn, who: Caller) -> str:
    try:
        load_bundle(
            scenario,
            reading=body.reading,
            variant=body.variant,
            root=(REPO / body.seed_dir)
            if body.seed_dir and not Path(body.seed_dir).is_absolute()
            else body.seed_dir,
        )
    except FixtureNotFound as exc:
        raise NotFound(str(exc), kind="scenario", id=scenario) from exc
    run_id = request_replay(
        app,
        scenario,
        reading=body.reading,
        variant=body.variant,
        actor=who.actor,
        role=who.role,
        seed_dir=body.seed_dir,
        enqueue=False,
    )
    execute_replay(
        {
            "payload": {
                "run_id": run_id,
                "scenario": scenario,
                "reading": body.reading,
                "variant": body.variant,
                "seed_dir": body.seed_dir,
            }
        },
        app,
    )
    return run_id


@router.get(
    "/scenarios",
    response_model=list[ScenarioInfo],
    summary="A-H (part1 and corrected), I-Q, R and the 10 variants",
)
def list_scenarios(*, who: Annotated[Caller, Depends(caller)]) -> list[ScenarioInfo]:
    return _scenario_info(index_entries(default_root()))


@router.post(
    "/scenarios/reseed",
    response_model=dict[str, Any],
    summary="Regenerate and rename fixtures into data/fixtures-seed-<seed>; rerun A-H",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def reseed(*, body: ReseedIn, who: Annotated[Caller, Depends(caller)]) -> dict[str, Any]:
    script = REPO / "scripts" / "reseed_and_rename.py"
    proc = subprocess.run(  # noqa: S603 (fixed argv, no shell)
        [sys.executable, str(script), "--seed", str(body.seed)],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if proc.returncode != 0:
        raise ValidationFailed(f"reseed failed: {proc.stderr[-400:]}", field="seed")
    seed_dir = f"data/fixtures-seed-{body.seed}"
    live_cfg = wiring.get_app().config
    eval_app = wiring.build_app(
        live_cfg,
        overrides={"audit_store": "sqlite_test", "clock": "fixture", "reasoning": "rules"},
    )
    entries = index_entries(default_root())
    rows: list[dict[str, Any]] = []
    for sid in entries["part1"]:
        base_run = _replay(eval_app, sid, ReplayIn(reading="corrected"), who)
        seeded_run = _replay(eval_app, sid, ReplayIn(reading="corrected", seed_dir=seed_dir), who)
        before, after = _fingerprint(eval_app, base_run), _fingerprint(eval_app, seeded_run)
        same = {k: v for k, v in before.items() if k != "incident_id"} == {
            k: v for k, v in after.items() if k != "incident_id"
        }
        rows.append(
            {
                "scenario": sid,
                "default": before,
                "reseeded": after,
                "same_decisions": same,
                "different_ids": before.get("incident_id") != after.get("incident_id"),
            }
        )
    map_path = REPO / seed_dir / "RENAME_MAP.json"
    return {
        "seed": body.seed,
        "seed_dir": seed_dir,
        "rename_map": str(map_path) if map_path.exists() else None,
        "rows": rows,
        "same_decisions": all(r["same_decisions"] for r in rows),
        "different_ids": all(r["different_ids"] for r in rows),
        "evaluated": any(r["default"].get("status") not in (None, "not_computed") for r in rows),
    }


def _fingerprint(app: wiring.App, run_id: str) -> dict[str, Any]:
    rows = [r for r in app.ports.audit_store.projection("incidents") if r.get("run_id") == run_id]
    if not rows:
        return {"status": "not_computed", "incident_id": None}
    row = max(rows, key=lambda r: str(r.get("updated_at") or ""))
    evidence: dict[str, Any] = {}
    for ev in app.ports.audit_store.read(f"incident:{row['id']}"):
        payload = getattr(ev, "payload", {})
        for key in ("object_kind", "object_name", "field", "mechanism", "guard", "verdict"):
            if payload.get(key) is not None:
                evidence.setdefault(key, payload[key])
    return {
        "status": row.get("status"),
        "severity": row.get("severity"),
        "incident_id": row["id"],
        **evidence,
    }


@router.post(
    "/scenarios/{scenario_id}/replay",
    response_model=ReplayOut,
    summary="Start a replay run; returns run_id and incident_ids",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def replay_scenario(
    *, scenario_id: str, body: ReplayIn, who: Annotated[Caller, Depends(caller)]
) -> ReplayOut:
    app = wiring.get_app()
    run_id = _replay(app, scenario_id, body, who)
    return ReplayOut(run_id=run_id, incident_ids=_incident_ids(app, run_id))


@router.post(
    "/faults/{name}",
    response_model=FaultOut,
    summary="Local-only fault injection; returns the command run",
    dependencies=[Depends(require_permission("run_scenarios"))],
)
def inject_fault(
    *,
    name: Literal[
        "collector_outage",
        "kill_worker",
        "kill_api1",
        "llm_outage",
        "split_sampler",
        "exemplars_off",
        "exemplars_on",
    ],
    who: Annotated[Caller, Depends(caller)],
) -> FaultOut:
    if os.environ.get("DUIPATA_DEMO") != "1":
        raise Forbidden("fault injection is local-only; set DUIPATA_DEMO=1", required_role="sre-oncall")
    if name == "llm_outage":
        until = datetime.now(UTC) + timedelta(seconds=120)
        wiring.get_app().ports.audit_store.platform_state_set(
            "reasoning_forced_open", {"until": until.isoformat(), "by": who.actor}
        )
        return FaultOut(fault=name, command="platform_state reasoning_forced_open = 120s", local_only=True)
    argv = FAULT_COMMANDS.get(name)
    if argv is None:
        raise NotFound(
            f"unknown fault '{name}'", kind="fault", id=name, allowed=sorted([*FAULT_COMMANDS, "llm_outage"])
        )
    subprocess.Popen(argv, cwd=REPO)  # noqa: S603 (fixed allowlist, never user-supplied)
    return FaultOut(fault=name, command=" ".join(argv), local_only=True)


@router.get("/adapters", response_model=AdapterMatrix, summary="Port -> adapter matrix")
def get_adapters(*, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    return _matrix(wiring.get_app())


def _write_adapters(changes: dict[str, str]) -> None:
    path = wiring.config_dir() / "adapters.yaml"
    current = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    options = adapter_options()
    for port, name in changes.items():
        if port not in options:
            raise ValidationFailed(f"unknown port '{port}'", field="port", valid=sorted(options))
        if name not in options[port]:
            raise ValidationFailed(f"unknown adapter '{name}' for {port}", field=port, valid=options[port])
        current[port] = name
    AdaptersConfig.model_validate(current)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="adapters-", suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            yaml.safe_dump(current, fh, sort_keys=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


@router.put(
    "/adapters",
    response_model=AdapterMatrix,
    summary="Config-only adapter swap",
    dependencies=[Depends(require_permission("swap_adapters"))],
)
def put_adapters(*, body: AdaptersPut, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    _write_adapters(body.changes)
    return _matrix(wiring.reload(actor=who.actor))


@router.post(
    "/adapters/reload",
    response_model=AdapterMatrix,
    summary="Re-read config/adapters.yaml and rewire ports",
    dependencies=[Depends(require_permission("swap_adapters"))],
)
def reload_adapters(*, who: Annotated[Caller, Depends(caller)]) -> AdapterMatrix:
    return _matrix(wiring.reload(actor=who.actor))

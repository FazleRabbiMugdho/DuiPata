#!/usr/bin/env python3
"""Replay A-H (both readings) and, with --all, I-R plus the 10 variants (A13/A21).

  python scripts/run_scenarios.py            # A-H, both readings, against the API
  python scripts/run_scenarios.py --local    # in-process with the sqlite store
  python scripts/run_scenarios.py --all      # adds I-R and every variant

The table has one row per scenario and reading. A HIT means the oracle expected an incident
and one exists; MISS means it did not. Rows are UNSUPPORTED while Tracks 1-3 are stubs.
Exit code is non-zero on any MISS so CI can gate on it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DUIPATA_CONFIG_DIR", str(REPO / "config"))
os.environ.setdefault("FIXTURES_DIR", str(REPO / "hackathon-materials" / "fixtures"))

from adapters.fixtures.loader import default_root, index_entries  # noqa: E402

CASES = REPO / "hackathon-materials" / "tests" / "acceptance"
PAGE_BURN = 14.4


def _cases(name: str) -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in json.loads((CASES / name).read_text(encoding="utf-8"))["cases"]}


def _jobs(everything: bool) -> list[tuple[str, str]]:
    entries = index_entries(default_root())
    jobs = [(sid, reading) for sid in entries["part1"] for reading in ("corrected", "part1")]
    if everything:
        jobs += [(sid, "corrected") for sid in entries["advanced"]]
        jobs += [("R", "corrected")]
        jobs += [(vid, "corrected") for vid in entries["variants"]]
    return jobs


def _local_run(scenario: str, reading: str) -> dict[str, Any]:
    import wiring
    from worker.handlers_pipeline import execute_replay, request_replay

    app = wiring.build_app(overrides={"audit_store": "sqlite_test", "clock": "fixture", "reasoning": "rules"})
    run_id = request_replay(app, scenario, reading=reading, enqueue=False)
    execute_replay({"payload": {"run_id": run_id, "scenario": scenario, "reading": reading}}, app)
    store = app.ports.audit_store
    rows = [r for r in store.projection("incidents") if r.get("run_id") == run_id]
    events = list(store.read(f"run:{run_id}"))
    for row in rows:
        events += store.read(f"incident:{row['id']}")
    by_type: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        by_type.setdefault(getattr(ev, "type", ""), []).append(getattr(ev, "payload", {}))
    indicator = (by_type.get("indicator_computed") or [{}])[-1]
    cause = (
        (by_type.get("cause_attributed") or [{}])[-1].get("attribution")
        or (by_type.get("cause_attributed") or [{}])[-1]
    )
    plan = (by_type.get("plan_proposed") or [{}])[-1]
    guards = plan.get("guard_verdicts") or (plan.get("plan") or {}).get("actions", [{}])[0].get("guard_verdicts")
    deciding = next((g.get("guard") for g in guards or [] if g.get("verdict") != "allow"), None)
    budget = indicator.get("budget") or {}
    return {
        "run_id": run_id,
        "status": rows[0]["status"] if rows else None,
        "severity": rows[0].get("severity") if rows else None,
        "cause": f"{cause.get('object_kind')}/{cause.get('object_name')}" if cause.get("object_name") else None,
        "guard": deciding,
        "burn": indicator.get("single_window_burn"),
        "budget": budget.get("consumed"),
        "chain_ended": next((p.get("reason") for p in by_type.get("chain_ended", [])), None),
        "incidents": len(rows),
    }


def _http(path: str, body: dict[str, Any] | None = None) -> Any:
    import urllib.request

    base = os.environ.get("DUIPATA_API_BASE", "http://localhost:8080")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{base}{path}",
        data=data,
        method="POST" if data else "GET",
        headers={"Content-Type": "application/json", "X-DuiPata-Role": "sre-oncall"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
            return json.load(r)
    except Exception as exc:  # noqa: BLE001 (the table reports the reason)
        return {"error": f"{type(exc).__name__}: {exc}"}


def _http_run(scenario: str, reading: str) -> dict[str, Any]:
    out = _http(f"/scenarios/{scenario}/replay", {"reading": reading})
    if "error" in out:
        return {"run_id": None, "status": "ERROR", "cause": out["error"], "incidents": 0, "severity": None}
    detail: dict[str, Any] = {}
    for iid in out.get("incident_ids") or []:
        detail = _http(f"/incidents/{iid}")
        break
    incident = detail.get("incident") or {}
    return {
        "run_id": out.get("run_id"),
        "status": incident.get("status"),
        "severity": incident.get("severity"),
        "cause": (detail.get("attribution") or {}).get("object_name"),
        "guard": None,
        "burn": (detail.get("indicator") or {}).get("single_window_burn"),
        "budget": ((detail.get("indicator") or {}).get("budget") or {}).get("consumed"),
        "chain_ended": None,
        "incidents": len(out.get("incident_ids") or []),
    }


def _verdict(scenario: str, reading: str, result: dict[str, Any]) -> str:
    part1 = _cases("cases-part1.json")
    case = part1.get(scenario)
    if case:
        block = case.get("corrected") if reading == "corrected" else None
        visible = (block or {}).get("user_visible") or case.get("user_visible") or {}
        burn = visible.get("burn_rate")
        if burn is None and case.get("requests") and case.get("raw_errors") is not None:
            burn = (float(case["raw_errors"]) / float(case["requests"])) / 0.001
        if burn is not None and burn >= PAGE_BURN:
            return "HIT" if result["incidents"] else "MISS"
        return "HIT" if (not result["incidents"] or result["severity"] != "SEV-1") else "MISS"
    if scenario == "R":
        return "HIT" if result["status"] == "ESCALATED" else "MISS"
    return "HIT" if result["incidents"] else "MISS"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="also I-R and the 10 variants")
    ap.add_argument("--local", action="store_true", help="run in-process, no API needed")
    ap.add_argument("--out", default=str(REPO / "data" / "runs"))
    args = ap.parse_args()

    rows: list[dict[str, Any]] = []
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for scenario, reading in _jobs(args.all):
        result = _local_run(scenario, reading) if args.local else _http_run(scenario, reading)
        verdict = _verdict(scenario, reading, result)
        if result["status"] is None and result.get("chain_ended"):
            verdict = "UNSUPPORTED"
        rows.append({"scenario": scenario, "reading": reading, "verdict": verdict, **result})

    width = max(len("scenario"), *(len(str(r["scenario"])) for r in rows)) + 2
    header = f"{'scenario':<{width}}{'reading':<11}{'status':<18}{'severity':<14}{'cause':<34}{'guard':<24}{'burn':>8}{'verdict':>12}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['scenario']:<{width}}{r['reading']:<11}{str(r['status'] or '-'):<18}"
            f"{str(r['severity'] or '-'):<14}{str(r['cause'] or '-'):<34}{str(r['guard'] or '-'):<24}"
            f"{str(r['burn'] if r['burn'] is not None else '-'):>8}{r['verdict']:>12}"
        )

    out = Path(args.out) / f"{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"generated_at": stamp, "rows": rows}, indent=2), encoding="utf-8")
    failures = [r for r in rows if r["verdict"] in ("MISS", "UNSUPPORTED")]
    print(f"\n{len(rows)} rows, {len(failures)} not green; wrote {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

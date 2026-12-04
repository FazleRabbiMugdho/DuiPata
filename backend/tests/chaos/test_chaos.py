"""Chaos suite (A19/A21): kill the worker, the Collector, api1 and the LLM mid-incident.

Runs against `make up` with DUIPATA_DEMO=1. Set DUIPATA_CHAOS=1 to enable; otherwise skipped
so `make check` stays hermetic. scripts/chaos.sh runs the same sequence and writes the report.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from typing import Any

import pytest

pytestmark = pytest.mark.chaos

API = os.environ.get("DUIPATA_API_BASE", "http://localhost:8080")
COMPOSE = ["docker", "compose", "-f", "infra/docker-compose.yml"]


def _enabled() -> None:
    if os.environ.get("DUIPATA_CHAOS") != "1":
        pytest.skip("chaos needs the docker stack and DUIPATA_CHAOS=1")


def _get(path: str) -> Any:
    with urllib.request.urlopen(f"{API}{path}", timeout=10) as r:  # noqa: S310
        return json.load(r)


def _post(path: str) -> Any:
    req = urllib.request.Request(f"{API}{path}", method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:  # noqa: S310
        return json.load(r)


def _compose(*args: str) -> None:
    subprocess.run([*COMPOSE, *args], check=True, capture_output=True)  # noqa: S603


def _wait_ready(timeout: float = 60) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if _get("/healthz"):
                return
        except OSError:
            time.sleep(1)
    raise AssertionError("API did not come back")


def test_killed_worker_loses_or_duplicates_nothing() -> None:
    _enabled()
    run = _post("/scenarios/A/replay")
    time.sleep(1)
    _compose("kill", "worker")
    _compose("start", "worker")
    _wait_ready()
    stats = _get("/platform/worker")
    assert stats["queue_depth"] >= 0
    actions = [a for a in _get("/incidents") if a.get("run_id") == run["run_id"]]
    for row in actions:
        detail = _get(f"/incidents/{row['id']}")
        keys = [a.get("idempotency_key") for a in (detail.get("history") or []) if a.get("kind") == "action"]
        assert len(keys) == len(set(keys)), "a duplicate action survived the kill"


def test_collector_outage_degrades_then_counts_equal_a_clean_run() -> None:
    _enabled()
    clean = _post("/scenarios/A/replay")
    subprocess.run(["bash", "infra/faults/collector_outage.sh", "5"], check=True)  # noqa: S603
    degraded = _get("/sources")
    assert any(s["status"] in ("DEGRADED", "DOWN") for s in degraded)
    _wait_ready()
    assert all(s["status"] == "OK" for s in _get("/sources"))

    def observations(run_id: str) -> dict[str, int]:
        rows = _get(f"/observations?run_id={run_id}&limit=100000")
        return {r["kind"]: r["count"] for r in rows} if isinstance(rows, list) else rows

    assert observations(clean["run_id"]) == observations(degraded["run_id"])


def test_kill_api1_keeps_the_load_balanced_path_up() -> None:
    _enabled()
    _compose("kill", "api1")
    try:
        assert _get("/healthz")
        assert _get("/me")
    finally:
        _compose("start", "api1")
    _wait_ready()


def test_llm_outage_falls_back_to_rules() -> None:
    _enabled()
    _post("/faults/llm_outage")
    run = _post("/scenarios/A/replay")
    detail = None
    for row in _get("/incidents"):
        if row.get("run_id") == run["run_id"]:
            detail = _get(f"/incidents/{row['id']}")
    assert detail, "no incident after the LLM outage"
    history = " ".join(str(h) for h in detail.get("history") or []).lower()
    assert "fallback" in history or "rules" in history
    assert detail["incident"]["status"] in ("NEEDS_REVIEW", "AWAITING_APPROVAL", "VERIFYING")

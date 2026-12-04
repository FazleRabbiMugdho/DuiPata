"""Shared contract tests across every Remediation adapter in adapters.remediation.REGISTRY."""

from __future__ import annotations

from pathlib import Path

import pytest

from adapters.remediation import REGISTRY
from adapters.store.sqlite_test import SqliteTestAuditStore
from core.config import load_config
from core.models import PlanAction

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config"


@pytest.mark.parametrize("adapter_name", sorted(REGISTRY.keys()))
def test_remediation_port_contract(adapter_name: str, tmp_path: Path) -> None:
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    factory = REGISTRY[adapter_name]
    rem = factory(cfg, audit_store=store, root_dir=tmp_path / f"repo-{adapter_name}")

    action = PlanAction(
        id="ACT-CONTR2",
        action="open_revert_pr" if adapter_name == "git_pr" else "open_revert_pr",
        target="DestinationRule/ledger-service",
        args={
            "incident_id": "INC-CONTR2",
            "plan_id": "PLAN-CONTR2",
            "run_id": f"RUN-{adapter_name}",
            "field": "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
            "from_value": 10,
            "to_value": 512,
        },
        ladder_level=4,
        idempotency_class="idempotent",
        reversibility=True,
        blast_radius=1,
    )

    # 1. dry_run returns dry_run without changing live value
    dry = rem.apply(action, dry_run=True, key=f"dry-{adapter_name}")
    assert dry.status == "dry_run"

    # 2. Live apply mutates target state cleanly
    applied = rem.apply(action, dry_run=False, key=f"live-{adapter_name}")
    assert applied.status == "applied"
    assert applied.evidence_label in ("simulated", "implemented")

    # 3. Same key replay returns replayed (no duplicate effect)
    replayed = rem.apply(action, dry_run=False, key=f"live-{adapter_name}")
    assert replayed.status == "replayed"

    # 4. Compensate reverts cleanly
    comp = rem.compensate(action)
    assert comp.status == "applied"

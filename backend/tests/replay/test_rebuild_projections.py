"""Replay integrity test: rebuild all 4 projection views from raw event log and match byte-for-field."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

import wiring
from adapters.clock.fixture import FixtureClock
from adapters.remediation.simulated_cluster import SimulatedClusterRemediation
from adapters.store.outbox_dispatch import rebuild_track3_views
from adapters.store.sqlite_test import SqliteTestAuditStore
from api.main import create_app
from core.config import load_config
from core.events import incident_stream, make_event
from core.lifecycle import Command, State, TransitionContext, transition
from core.models import Attribution, BlastRadius, ChangeEvent, FieldChange, SliResult
from core.models.slo import BudgetStatus
from core.pipeline import Ports
from worker.handlers_remediation import HANDLERS

CONFIG_DIR = Path(__file__).resolve().parents[3] / "config"
BASE_NOW = datetime(2026, 12, 3, 2, 0, 0, tzinfo=UTC)


def test_rebuild_projections_restores_all_four_views_identically() -> None:
    cfg = load_config(CONFIG_DIR)
    store = SqliteTestAuditStore()
    clock = FixtureClock(BASE_NOW)
    rem = SimulatedClusterRemediation(cfg, audit_store=store)
    app_state = wiring.App(
        config=cfg, ports=Ports(audit_store=store, clock=clock, remediation=rem), choices={}
    )
    prev = wiring._app
    wiring._app = app_state
    client = TestClient(create_app())
    try:
        iid = "INC-REPLAY"
        stream = incident_stream(iid)
        run_id = "RUN-REPLAY22"
        ce = ChangeEvent(
            id="CHG-REP",
            source="git",
            object_kind="DestinationRule",
            object_name="ledger-service",
            author="dev-a",
            committed_at=BASE_NOW - timedelta(minutes=15),
        )
        sli = SliResult(
            service="payments-api",
            good=25740,
            total=30000,
            sli=0.858,
            error_rate=0.142,
            single_window_burn=142.0,
            budget=BudgetStatus(total=259200.0, consumed=4260.0, remaining=254940.0, consumed_pct=1.64),
            config_snapshot_id="test",
        )
        attr = Attribution(
            object_kind="DestinationRule",
            object_name="ledger-service",
            fields=[FieldChange(field="http1MaxPendingRequests", previous_value=1024, current_value=8)],
            mechanism="pending_queue_overflow",
            change_event=ce,
            evidence_ids=["EV-R1"],
            support_text="queue cap dropped",
        )
        blast = BlastRadius(
            services=["payments-api"], routes=["/v1/payments/charge"], user_visible_requests=4260
        )
        ev_kw = dict(
            actor="rules",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id="test",
            ts=BASE_NOW,
        )
        tctx = TransitionContext(
            incident_id=iid,
            run_id=run_id,
            actor="rules",
            role="system",
            decision_source="rule_decided",
            config_snapshot_id="test",
            reason="seed",
        )
        st1, tr1 = transition(State.DETECTED, Command.START_ATTRIBUTION, tctx)
        _, tr2 = transition(st1, Command.ATTRIBUTE, tctx)
        store.append(
            stream,
            [
                make_event(
                    "incident_detected",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": iid,
                        "service": "payments-api",
                        "severity": "SEV-1",
                        "status": "DETECTED",
                        "change_events": [ce.model_dump(mode="json")],
                    },
                    **ev_kw,
                ),
                make_event(
                    "indicator_computed",
                    stream,
                    {"run_id": run_id, "incident_id": iid, "sli": sli.model_dump(mode="json")},
                    **ev_kw,
                ),
                *tr1,
                make_event(
                    "cause_attributed",
                    stream,
                    {
                        "run_id": run_id,
                        "incident_id": iid,
                        "attribution": attr.model_dump(mode="json"),
                        "blast_radius": blast.model_dump(mode="json"),
                    },
                    **ev_kw,
                ),
                *tr2,
            ],
            expected_seq=0,
        )
        plan = client.post(f"/incidents/{iid}/plans", json={"rationale": "plan"}).json()
        act = next(a for a in plan["actions"] if a["action"] == "open_revert_pr")
        client.post(
            f"/incidents/{iid}/approvals",
            headers={"X-DuiPata-Role": "platform-engineer"},
            json={"plan_id": plan["id"], "action_id": act["id"], "decision": "approve", "rationale": "ok"},
        )
        client.post(
            f"/incidents/{iid}/actions",
            headers={"X-DuiPata-Role": "sre-oncall"},
            json={
                "plan_id": plan["id"],
                "action_id": act["id"],
                "action": act["action"],
                "target": act["target"],
                "actor": "sre",
                "idempotency_key": "idem-replay-1",
            },
        )
        while claimed := store.outbox_claim("w", limit=5):
            for c in claimed:
                HANDLERS[c["kind"]](c["payload"], app_state)
                store.outbox_done(c["id"])
        client.post(
            f"/incidents/{iid}/closure",
            headers={"X-DuiPata-Role": "sre-oncall"},
            json={"recovery": "recovered", "rationale": "verified"},
        )

        # Capture pre-wipe projections across all 4 tables (ignoring volatile last_seq)
        def _norm(rows: list[dict]) -> list[dict]:
            return sorted(
                [{k: v for k, v in r.items() if k != "last_seq"} for r in rows],
                key=lambda x: str(x.get("id") or x.get("service")),
            )

        before = {
            name: _norm(store.projection(name)) for name in ("incidents", "plans", "actions", "budgets")
        }

        # Wipe views completely & rebuild purely from event log!
        for name in ("incidents", "plans", "actions", "budgets"):
            store.views[name].clear()
        store.rebuild_projections()
        rebuild_track3_views(store)

        after = {name: _norm(store.projection(name)) for name in ("incidents", "plans", "actions", "budgets")}
        assert after == before
        assert after["budgets"][0]["consumed"] == 4260.0
    finally:
        wiring._app = prev

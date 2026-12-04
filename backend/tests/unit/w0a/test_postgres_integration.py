"""Real-Postgres checks in a throwaway database (skipped when no server is reachable)."""

from __future__ import annotations

import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest

from adapters.store.common import ConcurrencyError
from adapters.store.postgres_audit import PostgresAuditStore
from core.events import make_event
from core.lifecycle import State, TransitionContext, transition

BASE = os.environ.get("DATABASE_URL", "postgresql://duipata:duipata@localhost:5432/duipata")
MIGRATION = Path(__file__).resolve().parents[3] / "migrations" / "001_init.sql"


def _admin():
    return psycopg.connect(BASE, autocommit=True, connect_timeout=2)


@pytest.fixture()
def pg():
    try:
        admin = _admin()
    except psycopg.OperationalError:
        pytest.skip("no PostgreSQL reachable")
    name = "duipata_t_" + uuid.uuid4().hex[:8]
    admin.execute(f'CREATE DATABASE "{name}"')
    dsn = BASE.rsplit("/", 1)[0] + "/" + name
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(MIGRATION.read_text(encoding="utf-8"))
    store = PostgresAuditStore(dsn)
    yield store, dsn
    store.close()
    admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    admin.close()


def ev(stream="s", **p):
    return make_event("stage_completed", stream, p)


def test_event_and_outbox_commit_together_and_concurrency_is_enforced(pg) -> None:
    store, _ = pg
    store.append("s", [ev(), ev()], 0, outbox_rows=[{"kind": "k", "idempotency_key": "key-00001"}])
    assert store.last_seq("s") == 2 and store.outbox_stats().depth == 1
    with pytest.raises(ConcurrencyError):
        store.append("s", [ev()], 0)
    assert store.last_seq("s") == 2
    # a failing batch rolls back everything, outbox included
    with pytest.raises(ConcurrencyError):
        store.append_batch(
            [
                {
                    "stream_id": "a",
                    "events": [ev("a")],
                    "expected_seq": 0,
                    "outbox_rows": [{"kind": "k", "idempotency_key": "key-00002"}],
                },
                {"stream_id": "s", "events": [ev()], "expected_seq": 0},
            ]
        )
    assert store.last_seq("a") == 0 and store.outbox_stats().depth == 1


def test_two_workers_never_claim_the_same_row(pg) -> None:
    store, dsn = pg
    store.append(
        "s", [ev()], 0, outbox_rows=[{"kind": "k", "idempotency_key": f"key-{i:05d}"} for i in range(20)]
    )
    other = PostgresAuditStore(dsn)
    got: dict[str, list[int]] = {"w1": [], "w2": []}

    def work(name: str, s: PostgresAuditStore) -> None:
        while rows := s.outbox_claim(name, 3):
            got[name] += [r["id"] for r in rows]

    ts = [threading.Thread(target=work, args=(n, s)) for n, s in (("w1", store), ("w2", other))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    other.close()
    assert (
        sorted(got["w1"] + got["w2"]) == sorted(set(got["w1"] + got["w2"]))
        and len(got["w1"] + got["w2"]) == 20
    )


def test_stale_lease_is_reclaimed_and_dead_letter_after_five_attempts(pg) -> None:
    store, _ = pg
    store.append("s", [ev()], 0, outbox_rows=[{"kind": "k", "idempotency_key": "key-00001"}])
    row = store.outbox_claim("killed-worker", 1)[0]
    assert store.outbox_reclaim(lease_s=3600) == 0
    assert store.outbox_reclaim(lease_s=-1) == 1
    for _ in range(2, 6):
        row = store.outbox_claim("w", 1)[0]
        status = store.outbox_fail(row["id"], "boom", max_attempts=5)
        assert status == ("dead" if row["attempts"] >= 5 else "pending")
    assert store.outbox_stats().dead == 1


def test_idempotency_ledger_and_platform_state(pg) -> None:
    store, _ = pg
    assert store.idempotency_put("key-00001", "h1", 200, {"a": 1}, "s")
    assert not store.idempotency_put("key-00001", "h2", 200, {"a": 2}, "s")
    assert store.idempotency_get("key-00001")["response"] == {"a": 1}
    store.platform_state_set("kill_switch", {"on": True})
    assert store.platform_state_get("kill_switch") == {"on": True}


def test_requests_copy_dedupe_and_sql_aggregation(pg) -> None:
    store, _ = pg
    t = datetime(2026, 5, 4, 1, 0, tzinfo=UTC)
    rows = [
        {
            "id": f"REQ-{i:05d}",
            "ts": t,
            "route": "/v1/payments",
            "service": "payments-api",
            "outcome": "error" if i < 30 else "success",
            "attempt_number": 1 + (i % 2),
            "is_canary": i < 10,
            "mesh_rejected": False,
            "latency_ms": 20,
        }
        for i in range(100)
    ]
    assert store.put_requests("RUN-ABCDEFGH", rows) == 100
    assert store.put_requests("RUN-ABCDEFGH", rows) == 0
    agg = store.aggregate_requests(
        "RUN-ABCDEFGH", ["outcome"], {"is_canary": False, "attempt_number__lte": 1}
    )
    assert {b.bucket["outcome"]: b.count for b in agg} == {"error": 10, "success": 35}
    assert len(store.query_observations("RUN-ABCDEFGH", "request", {"limit": 5})) == 5
    with pytest.raises(ValueError):
        store.aggregate_requests("RUN-ABCDEFGH", ["id) FROM x; --"])


def test_observations_dedupe_per_run_and_allow_same_id_in_another_run(pg) -> None:
    store, _ = pg
    rows = [
        {"id": "MET-1", "source": "fixture", "kind": "metric", "entity": "payments-api", "payload": {"v": 1}}
    ]
    assert store.put_observations("RUN-AAAAAAAA", rows) == 1
    assert store.put_observations("RUN-AAAAAAAA", rows) == 0
    assert store.put_observations("RUN-BBBBBBBB", rows) == 1


def test_projection_is_written_in_the_append_transaction_and_rebuilds_identically(pg) -> None:
    store, _ = pg
    iid, stream = "INC-ABCDEF", "incident:INC-ABCDEF"
    det = make_event(
        "incident_detected", stream, {"incident_id": iid, "run_id": "RUN-ABCDEFGH", "summary": "x"}
    )
    state, evs = transition(State.DETECTED, "start_attribution", TransitionContext(iid, "RUN-ABCDEFGH"))
    store.append(stream, [det, *evs], 0)
    live = {k: v for k, v in store.projection("incidents")[0].items() if k != "updated_at"}
    assert live["status"] == "ATTRIBUTING" and live["last_seq"] == 2
    store.rebuild_projections()
    again = {k: v for k, v in store.projection("incidents")[0].items() if k != "updated_at"}
    assert again == live

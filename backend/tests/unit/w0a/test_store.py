from __future__ import annotations

from datetime import UTC, datetime

import pytest

from adapters.store.common import ConcurrencyError
from core.events import make_event


def ev(t="stage_completed", stream="s", **p):
    return make_event(t, stream, {"incident_id": "INC-ABCDEF", **p})


def test_append_enforces_optimistic_concurrency(store) -> None:
    store.append("s", [ev(), ev()], expected_seq=0)
    assert store.last_seq("s") == 2
    with pytest.raises(ConcurrencyError):
        store.append("s", [ev()], expected_seq=0)


def test_outbox_row_is_written_with_the_event_and_deduped_by_key(store) -> None:
    row = {"kind": "execute_action", "payload": {"a": 1}, "idempotency_key": "k-0001"}
    store.append("s", [ev()], 0, outbox_rows=[row])
    store.append("s", [ev()], 1, outbox_rows=[row])
    assert store.outbox_stats().depth == 1


def test_claim_is_exclusive_and_reclaim_returns_stale_rows(store) -> None:
    store.append(
        "s", [ev()], 0, outbox_rows=[{"kind": "k", "idempotency_key": f"k-{i:04d}"} for i in range(5)]
    )
    a, b = store.outbox_claim("w1", 3), store.outbox_claim("w2", 10)
    assert len(a) == 3 and len(b) == 2 and not {r["id"] for r in a} & {r["id"] for r in b}
    assert store.outbox_reclaim(lease_s=-1) == 5
    assert len(store.outbox_claim("w3", 10)) == 5


def test_failures_retry_then_go_dead(store) -> None:
    store.append("s", [ev()], 0, outbox_rows=[{"kind": "k", "idempotency_key": "k-0001"}])
    for expected in ("pending", "pending", "dead"):
        row = store.outbox_claim("w", 1)[0] if expected != "dead" else store.outbox_claim("w", 1)[0]
        assert store.outbox_fail(row["id"], "boom", max_attempts=3) == expected


def test_idempotency_ledger_first_write_wins(store) -> None:
    assert store.idempotency_put("key-00001", "h1", 200, {"ok": 1}, "s")
    assert not store.idempotency_put("key-00001", "h2", 500, {"ok": 2}, "s")
    assert store.idempotency_get("key-00001")["request_hash"] == "h1"


def test_observations_never_double_count_on_replay(store) -> None:
    rows = [
        {"id": "MET-1", "source": "fixture", "kind": "metric", "entity": "payments-api", "payload": {"v": 1}}
    ]
    assert store.put_observations("RUN-ABCDEFGH", rows) == 1
    assert store.put_observations("RUN-ABCDEFGH", rows) == 0
    assert store.put_observations("RUN-ZZZZZZZZ", rows) == 1  # same fixture id, another run
    assert len(store.query_observations("RUN-ABCDEFGH", "metric")) == 1


def test_request_aggregation(store) -> None:
    t = datetime(2026, 5, 4, 1, 0, tzinfo=UTC)
    rows = [
        {
            "id": f"REQ-{i:05d}",
            "ts": t,
            "route": "/v1/payments",
            "service": "payments-api",
            "outcome": "error" if i < 3 else "success",
            "attempt_number": 1,
            "is_canary": i == 0,
            "mesh_rejected": False,
            "latency_ms": 10,
        }
        for i in range(10)
    ]
    assert store.put_requests("RUN-ABCDEFGH", rows) == 10
    assert store.put_requests("RUN-ABCDEFGH", rows) == 0
    got = {
        b.bucket["outcome"]: b.count
        for b in store.aggregate_requests("RUN-ABCDEFGH", ["outcome"], {"is_canary": False})
    }
    assert got == {"error": 2, "success": 7}
    with pytest.raises(ValueError):
        store.aggregate_requests("RUN-ABCDEFGH", ["id; DROP TABLE x"])


def test_projection_follows_the_stream_and_rebuilds_identically(store) -> None:
    from core.lifecycle import State, TransitionContext, transition

    iid, evs, state = (
        "INC-ABCDEF",
        [
            make_event(
                "incident_detected",
                "incident:INC-ABCDEF",
                {"incident_id": "INC-ABCDEF", "run_id": "RUN-ABCDEFGH"},
            )
        ],
        State.DETECTED,
    )
    state, e = transition(state, "start_attribution", TransitionContext(iid, "RUN-ABCDEFGH"))
    store.append("incident:INC-ABCDEF", evs + e, 0)
    live = dict(store.projection("incidents")[0])
    store.rebuild_projections()
    again = store.projection("incidents")[0]
    assert live["status"] == again["status"] == "ATTRIBUTING"

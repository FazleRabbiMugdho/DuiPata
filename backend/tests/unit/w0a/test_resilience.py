from __future__ import annotations

import pytest

from adapters.resilience import Bulkhead, BulkheadFull, CircuitBreaker, CircuitOpen, RetryBudget, guard


class Clk:
    t = 0.0

    def __call__(self):
        return self.t


def boom():
    raise RuntimeError("down")


def test_breaker_opens_after_two_failures_then_half_opens() -> None:
    clk = Clk()
    cb = CircuitBreaker("llm", failures=2, window_s=60, open_s=120, clock=clk)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            cb.call(boom)
    assert cb.state == "open"
    with pytest.raises(CircuitOpen):
        cb.call(lambda: 1)
    clk.t = 121
    assert cb.state == "half_open" and cb.call(lambda: 7) == 7 and cb.state == "closed"


def test_failures_outside_the_window_do_not_open() -> None:
    clk = Clk()
    cb = CircuitBreaker("x", failures=2, window_s=60, open_s=120, clock=clk)
    with pytest.raises(RuntimeError):
        cb.call(boom)
    clk.t = 61
    with pytest.raises(RuntimeError):
        cb.call(boom)
    assert cb.state == "closed"


def test_retry_budget_caps_retries_at_ten_percent() -> None:
    b = RetryBudget(0.10, min_retries=0)
    for _ in range(100):
        b.note_call()
    assert sum(b.allow_retry() for _ in range(50)) == 10


def test_bulkhead_rejects_when_full() -> None:
    import threading

    gate = threading.Event()
    bh = Bulkhead("slow", size=1)
    t = threading.Thread(target=lambda: bh.run(gate.wait, timeout=5))
    t2 = threading.Thread(target=lambda: bh.run(gate.wait, timeout=5))
    t.start()
    t2.start()
    import time

    time.sleep(0.2)
    with pytest.raises(BulkheadFull):
        bh.run(lambda: 1)
    gate.set()
    t.join()
    t2.join()


def test_guard_only_wraps_outbound_ports() -> None:
    class P:
        def go(self):
            return 5

    assert guard("clock", P()).go() == 5
    assert guard("metrics", P()).go() == 5

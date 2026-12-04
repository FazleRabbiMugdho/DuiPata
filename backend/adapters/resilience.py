"""Circuit Breaker, Bulkhead and Retry Budget (§19) wrapped around every outbound adapter."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any


class CircuitOpen(RuntimeError):
    def __init__(self, name: str, retry_in_s: float) -> None:
        super().__init__(f"circuit '{name}' is open; retry in {retry_in_s:.0f}s")
        self.name, self.retry_in_s = name, retry_in_s


class BulkheadFull(RuntimeError):
    pass


class CircuitBreaker:
    """Opens after `failures` errors inside `window_s`; half-opens after `open_s`."""

    def __init__(
        self,
        name: str,
        failures: int = 2,
        window_s: float = 60,
        open_s: float = 120,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name, self.failures, self.window_s, self.open_s, self._clock = (
            name,
            failures,
            window_s,
            open_s,
            clock,
        )
        self._errors: deque[float] = deque()
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        with self._lock:
            if self._opened_at is None:
                return "closed"
            return "half_open" if self._clock() - self._opened_at >= self.open_s else "open"

    def call(self, fn: Callable[..., Any], *a: Any, **kw: Any) -> Any:
        with self._lock:
            if self._opened_at is not None:
                waited = self._clock() - self._opened_at
                if waited < self.open_s:
                    raise CircuitOpen(self.name, self.open_s - waited)
        try:
            out = fn(*a, **kw)
        except CircuitOpen:
            raise
        except Exception:
            self._record_failure()
            raise
        with self._lock:
            self._opened_at = None
            self._errors.clear()
        return out

    def _record_failure(self) -> None:
        now = self._clock()
        with self._lock:
            self._errors.append(now)
            while self._errors and now - self._errors[0] > self.window_s:
                self._errors.popleft()
            if len(self._errors) >= self.failures or self._opened_at is not None:
                self._opened_at = now


class Bulkhead:
    """Bounded worker pool per adapter, so a slow dependency cannot starve the others."""

    def __init__(self, name: str, size: int = 4) -> None:
        self.name = name
        self._pool = ThreadPoolExecutor(max_workers=size, thread_name_prefix=f"bh-{name}")
        self._sem = threading.BoundedSemaphore(size * 2)

    def run(self, fn: Callable[..., Any], *a: Any, timeout: float | None = 30, **kw: Any) -> Any:
        if not self._sem.acquire(blocking=False):
            raise BulkheadFull(f"bulkhead '{self.name}' is full")
        try:
            return self._pool.submit(fn, *a, **kw).result(timeout=timeout)
        finally:
            self._sem.release()


class RetryBudget:
    """Retries may be at most `ratio` of recent calls, so retries cannot amplify an outage."""

    def __init__(self, ratio: float = 0.10, min_retries: int = 1) -> None:
        self.ratio, self.min_retries = ratio, min_retries
        self.calls = 0
        self.retries = 0
        self._lock = threading.Lock()

    def note_call(self) -> None:
        with self._lock:
            self.calls += 1

    def allow_retry(self) -> bool:
        with self._lock:
            if self.retries < max(self.min_retries, int(self.calls * self.ratio)):
                self.retries += 1
                return True
            return False


class GuardedPort:
    """Proxy: every public method goes breaker -> bulkhead -> adapter, with one budgeted retry."""

    def __init__(
        self, port_name: str, port: Any, breaker: CircuitBreaker, bulkhead: Bulkhead, budget: RetryBudget
    ):
        self._port_name, self._port = port_name, port
        self.breaker, self.bulkhead, self.budget = breaker, bulkhead, budget

    def __getattr__(self, item: str) -> Any:
        attr = getattr(self._port, item)
        if item.startswith("_") or not callable(attr):
            return attr

        def guarded(*a: Any, **kw: Any) -> Any:
            self.budget.note_call()
            try:
                return self.breaker.call(self.bulkhead.run, attr, *a, **kw)
            except (CircuitOpen, BulkheadFull):
                raise
            except Exception:
                if self.budget.allow_retry():
                    return self.breaker.call(self.bulkhead.run, attr, *a, **kw)
                raise

        return guarded


OUTBOUND_PORTS = frozenset(
    {"metrics", "logs", "traces", "changes", "remediation", "reasoning", "notification"}
)


def guard(port_name: str, port: Any, failures: int = 2, window_s: float = 60, open_s: float = 120) -> Any:
    """Wrap outbound adapters only; the store and clock are in-process and need no breaker."""
    if port_name not in OUTBOUND_PORTS:
        return port
    return GuardedPort(
        port_name,
        port,
        CircuitBreaker(port_name, failures, window_s, open_s),
        Bulkhead(port_name, 4),
        RetryBudget(0.10),
    )

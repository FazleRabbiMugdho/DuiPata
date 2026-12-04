"""Live adapters behind the same ports as the fixture ones: Prometheus, Loki, Tempo. Vendor JSON becomes core types HERE and nowhere else.

Each returns the exact query text it ran, so an evidence link shows what to paste. Failures raise; the resilience guard (breaker,
bulkhead, retry budget) wraps these, and the callers turn a failure into a labelled gap, never a zero.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import Any

import httpx

from adapters.fixtures import acl
from core.collect.dedupe import stable_log_id
from core.models.telemetry import LogLine, MetricPoint, MetricSeries, TraceSpan
from core.ports.types import FixtureQuery, LogResult, MetricResult, TraceResult

from .fixture_query import selector


def _client(base: str, transport: httpx.BaseTransport | None, timeout: float = 5.0) -> httpx.Client:
    return httpx.Client(base_url=base, timeout=timeout, transport=transport)


def _ts(x: float | int | str) -> datetime:
    return datetime.fromtimestamp(float(x), tz=UTC)


class PrometheusMetrics:
    def __init__(self, base: str, transport: httpx.BaseTransport | None = None) -> None:
        self.http = _client(base, transport)
        self.gaps: list[dict[str, str]] = []  # e.g. exemplars dropped; Correlate reads this

    def _text(self, q: str | FixtureQuery, start: datetime, end: datetime) -> str:
        if isinstance(q, str):
            return q
        f = q.filters
        return selector(f["name"], f.get("labels", {}), f.get("absent_labels", [])) if f.get("name") else "up"

    def query(self, q: str | FixtureQuery, start: datetime, end: datetime, step: int = 60) -> MetricResult:
        text = self._text(q, start, end)
        r = self.http.get(
            "/api/v1/query_range",
            params={"query": text, "start": start.timestamp(), "end": end.timestamp(), "step": step},
        )
        r.raise_for_status()
        body = r.json()
        if body.get("status") != "success":
            raise RuntimeError(f"prometheus: {body.get('error', 'query failed')}")
        out = []
        for res in body["data"]["result"]:
            labels = {k: v for k, v in res["metric"].items() if k != "__name__"}
            name = res["metric"].get("__name__", text)
            sid = "PROM-" + hashlib.sha256(f"{name}{sorted(labels.items())}".encode()).hexdigest()[:10]
            out.append(
                MetricSeries(
                    id=sid,
                    name=name,
                    labels=labels,
                    type="gauge",
                    points=[MetricPoint(ts=_ts(t), value=float(v)) for t, v in res["values"]],
                    window_start=start,
                    window_end=end,
                )
            )
        self._exemplars(text, start, end)
        return MetricResult(
            series=out, query=f"query_range {text} [{int((end - start).total_seconds())}s step {step}s]"
        )

    def _exemplars(self, text: str, start: datetime, end: datetime) -> None:
        self.gaps = [g for g in self.gaps if g["kind"] != "exemplars_dropped"]
        try:
            r = self.http.get(
                "/api/v1/query_exemplars",
                params={"query": text, "start": start.timestamp(), "end": end.timestamp()},
            )
            ok = r.status_code == 200 and bool(r.json().get("data"))
        except httpx.HTTPError:
            ok = False
        if not ok:
            self.gaps.append(
                {
                    "kind": "exemplars_dropped",
                    "what": "no exemplars returned for this query",
                    "why": "exemplar-storage is disabled on Prometheus (or none were recorded); metric-to-trace joins fall back to labels",
                }
            )


class LokiLogs:
    def __init__(self, base: str, transport: httpx.BaseTransport | None = None) -> None:
        self.http = _client(base, transport)

    def query(self, q: str | FixtureQuery, start: datetime, end: datetime, limit: int = 200) -> LogResult:
        if isinstance(q, FixtureQuery):
            f = q.filters
            sel = (
                ",".join(f'{k}="{f[k]}"' for k in ("service_name", "service") if f.get(k))
                or 'service_name=~".+"'
            )
            text = "{" + sel.replace("service=", "service_name=") + "}"
        else:
            text = q
        r = self.http.get(
            "/loki/api/v1/query_range",
            params={
                "query": text,
                "start": int(start.timestamp() * 1e9),
                "end": int(end.timestamp() * 1e9),
                "limit": limit,
                "direction": "forward",
            },
        )
        r.raise_for_status()
        lines: list[LogLine] = []
        for stream in r.json()["data"]["result"]:
            labels = stream["stream"]
            svc = (
                acl.rewrite_service(labels.get("service_name") or labels.get("service"), [], "service")
                or "unknown"
            )
            for ts, msg in stream["values"]:
                ln = LogLine(
                    id="x",
                    timestamp=acl.parse_ts(ts),
                    service=svc,
                    severity=str(labels.get("severity_text", "INFO")).upper(),
                    message=msg,
                    trace_id=labels.get("trace_id") or None,
                    attributes={k: v for k, v in labels.items() if k not in ("service_name", "service")},
                    structured=acl.parse_log_message(msg),
                )
                lines.append(ln.model_copy(update={"id": stable_log_id(ln)}))
        return LogResult(lines=lines, query=text)


class TempoTraces:
    def __init__(self, base: str, transport: httpx.BaseTransport | None = None) -> None:
        self.http = _client(base, transport)

    @staticmethod
    def _spans(body: dict[str, Any]) -> list[TraceSpan]:
        batches = body.get("batches") or body.get("resourceSpans") or []
        return [TraceSpan.model_validate(d) for d in acl.flatten_spans({"resourceSpans": batches})]

    def get_trace(self, trace_id: str) -> TraceResult:
        r = self.http.get(f"/api/traces/{trace_id}")
        if r.status_code == 404:
            return TraceResult(spans=[], query=f"GET /api/traces/{trace_id}", partial=True)
        r.raise_for_status()
        return TraceResult(spans=self._spans(r.json()), query=f"GET /api/traces/{trace_id}")

    def search(self, q: str | FixtureQuery, start: datetime, end: datetime) -> TraceResult:
        if isinstance(q, FixtureQuery):
            f = q.filters
            conds = [f'resource.service.name="{f["service"]}"'] if f.get("service") else []
            conds += [f"status={f['status'].lower()}"] if f.get("status") else []
            conds += [f"kind={f['kind'].lower()}"] if f.get("kind") else []
            text = "{ " + " && ".join(conds or ["true"]) + " }"
        else:
            text = q
        r = self.http.get(
            "/api/search",
            params={"q": text, "start": int(start.timestamp()), "end": int(end.timestamp()), "limit": 50},
        )
        r.raise_for_status()
        spans: list[TraceSpan] = []
        for t in r.json().get("traces", []):
            spans += self.get_trace(t["traceID"]).spans
        return TraceResult(spans=spans, query=text)


def probe(url: str, transport: httpx.BaseTransport | None = None, timeout: float = 2.0) -> tuple[bool, str]:
    """One health probe: (ok, detail). Used by the source monitor for the Collector, Prometheus, Loki and Tempo."""
    try:
        with httpx.Client(timeout=timeout, transport=transport) as c:
            r = c.get(url)
        return (r.status_code < 400, f"{url} -> {r.status_code}")
    except httpx.HTTPError as exc:
        return (False, f"{url} -> {type(exc).__name__}")

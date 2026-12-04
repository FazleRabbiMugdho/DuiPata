"""Traces and structured logs (R13). OTel setup, one span per pipeline stage, one per port call, `llm.call` and `agent.tool.<name>`.

Nothing here can block the platform: the exporter batches and drops when the Collector is unreachable, and with OTEL_SDK_DISABLED=true
the spans still exist (no-op provider) but go nowhere.
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.trace import Status, StatusCode

from . import metrics

_provider: TracerProvider | None = None


def enabled() -> bool:
    return os.environ.get("OTEL_SDK_DISABLED", "false").lower() != "true"


def service_name() -> str:
    inst = os.environ.get("DUIPATA_INSTANCE", "local")
    return "duipata-worker" if inst == "worker" else f"duipata-api-{inst}"


def tracer() -> trace.Tracer:
    return (_provider or trace.get_tracer_provider()).get_tracer("duipata")


def configure(exporter: Any = None, *, simple: bool = False) -> TracerProvider:
    """Install a tracer provider. Tests pass an in-memory exporter; production passes nothing and gets OTLP."""
    global _provider
    prov = TracerProvider(
        resource=Resource.create({"service.name": service_name(), "service.namespace": "duipata"})
    )
    if exporter is None and enabled():
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

        exporter = OTLPSpanExporter(
            endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"),
            insecure=True,
            timeout=2,
        )
    if exporter is not None:
        prov.add_span_processor((SimpleSpanProcessor if simple else BatchSpanProcessor)(exporter))
    _provider = prov
    return prov


class JsonFormatter(logging.Formatter):
    """One JSON object per line, with the trace and span ids so a log joins its trace."""

    def format(self, record: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        out = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "service": service_name(),
        }
        if ctx.is_valid:
            out.update(trace_id=format(ctx.trace_id, "032x"), span_id=format(ctx.span_id, "016x"))
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def configure_logging() -> None:
    root = logging.getLogger()
    if any(isinstance(h.formatter, JsonFormatter) for h in root.handlers):
        return
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root.handlers = [h]
    root.setLevel(logging.INFO)
    if enabled():  # also over OTLP, so Loki has them
        try:
            from opentelemetry._logs import set_logger_provider
            from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
            from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
            from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

            lp = LoggerProvider(resource=Resource.create({"service.name": service_name()}))
            lp.add_log_record_processor(
                BatchLogRecordProcessor(
                    OTLPLogExporter(
                        endpoint=os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4317"),
                        insecure=True,
                        timeout=2,
                    )
                )
            )
            set_logger_provider(lp)
            root.addHandler(LoggingHandler(logger_provider=lp))
        except Exception:  # noqa: BLE001  (a missing log exporter must never stop the platform)
            logging.getLogger("duipata").warning("OTLP log export unavailable")


def setup(target: Any = None) -> None:
    """The API calls setup(app); the worker calls setup(None). Idempotent."""
    configure_logging()
    if _provider is None:
        configure()
    if target is None:
        try:
            metrics.serve_worker(int(os.environ.get("WORKER_METRICS_PORT", "9464")))
        except OSError:
            pass  # a second worker process on the same host
        return
    _mount_api(target)


def _mount_api(app: Any) -> None:
    from fastapi import Request, Response

    inst = os.environ.get("DUIPATA_INSTANCE", "local")
    flush = {"t": 0.0}

    @app.middleware("http")
    async def http_metrics(request: Request, call_next):  # type: ignore[no-untyped-def]
        t0 = time.perf_counter()
        code = 500
        try:
            resp = await call_next(request)
            code = resp.status_code
            return resp
        finally:
            route = getattr(request.scope.get("route"), "path", None) or "unmatched"
            if route not in ("/metrics", "/healthz"):
                metrics.observe_http(route, code, time.perf_counter() - t0, inst)
                if (
                    time.time() - flush["t"] > 5
                ):  # publish this instance's own numbers so any instance can report them all
                    flush["t"] = time.time()
                    try:
                        import wiring
                        from api import health_checks

                        health_checks.flush_own_stats(wiring.get_app().ports.audit_store, inst)
                    except Exception:  # noqa: BLE001
                        pass

    @app.get("/metrics", include_in_schema=False)
    def prometheus_metrics() -> Response:
        try:
            from . import collect

            collect.refresh()
        except Exception:  # noqa: BLE001  (a metrics scrape must never 500 because the store is down)
            logging.getLogger("duipata").exception("refreshing gauges failed")
        return Response(metrics.render(), media_type="text/plain; version=0.0.4")

    if enabled():
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(app, tracer_provider=_provider)
        except Exception:  # noqa: BLE001
            logging.getLogger("duipata").warning("FastAPI instrumentation unavailable")


# ---- pipeline stages -------------------------------------------------------------------------------------------
def instrument_runner(runner: Any) -> Any:
    """One `pipeline.run` span per run and one child span per stage with {run_id, incident_id, stage, outcome, chain_ended_reason}.

    Port calls made inside a stage become its children, so a run is ONE trace in Tempo. Also feeds the stage-duration histogram."""
    inner_stage, inner_run = runner._run_stage, runner.run  # noqa: SLF001

    def run_stage(stage: Any, ctx: Any) -> Any:
        t0 = time.perf_counter()
        with tracer().start_as_current_span(
            f"stage.{stage.name}",
            attributes={"run_id": ctx.run_id, "incident_id": ctx.incident_id or "", "stage": stage.name},
        ) as sp:
            ended = inner_stage(stage, ctx)
            sp.set_attribute("incident_id", ctx.incident_id or "")
            sp.set_attribute("outcome", "chain_ended" if ended is not None else "ok")
            if ended is not None:
                sp.set_attribute("chain_ended_reason", ended.reason)
        metrics.STAGE_DURATION.labels(stage.name).observe(time.perf_counter() - t0)
        return ended

    def run(ctx: Any) -> Any:
        with tracer().start_as_current_span("pipeline.run", attributes={"run_id": ctx.run_id}) as sp:
            ended = inner_run(ctx)
            sp.set_attribute("incident_id", ctx.incident_id or "")
            sp.set_attribute("outcome", "chain_ended" if ended is not None else "complete")
            if ended is not None:
                sp.set_attribute("chain_ended_stage", ended.stage)
                sp.set_attribute("chain_ended_reason", ended.reason)
            return ended

    runner._run_stage, runner.run = run_stage, run  # noqa: SLF001
    return runner


# ---- ports ------------------------------------------------------------------------------------------------------
class TracedPort:
    """A proxy that spans every port call. Reasoning calls are `llm.call`; telemetry reads also count toward query load."""

    def __init__(self, port_name: str, adapter: str, port: Any) -> None:
        self._port_name, self._adapter, self._port = port_name, adapter, port

    def __getattr__(self, item: str) -> Any:
        attr = getattr(self._port, item)
        if item.startswith("_") or not callable(attr):
            return attr

        def traced(*a: Any, **kw: Any) -> Any:
            llm = self._port_name == "reasoning"
            name = "llm.call" if llm else f"port.{self._port_name}.{item}"
            t0 = time.perf_counter()
            with tracer().start_as_current_span(name) as sp:
                sp.set_attribute("port", self._port_name)
                sp.set_attribute("adapter", self._adapter)
                sp.set_attribute("method", item)
                if self._port_name in ("metrics", "logs", "traces"):
                    metrics.QUERY_LOAD.labels(self._port_name).inc()
                try:
                    out = attr(*a, **kw)
                except Exception as exc:
                    sp.record_exception(exc)
                    sp.set_status(Status(StatusCode.ERROR, str(exc)[:200]))
                    sp.set_attribute("outcome", "error")
                    if llm:
                        metrics.LLM_CALLS.labels(self._adapter, "error").inc()
                    raise
                sp.set_attribute("outcome", "ok")
                sp.set_attribute("duration_ms", int((time.perf_counter() - t0) * 1000))
                if llm:
                    sp.set_attribute("model", getattr(out, "model", "") or "")
                    sp.set_attribute("tokens_in", int(getattr(out, "tokens_in", 0) or 0))
                    sp.set_attribute("tokens_out", int(getattr(out, "tokens_out", 0) or 0))
                    metrics.LLM_CALLS.labels(self._adapter, "ok").inc()
                return out

        return traced


def wrap_port(port_name: str, adapter_name: str, port: Any) -> Any:
    """Instrument a port: the audit store and clock are in-process and untouched; everything else is spanned."""
    if port_name in ("audit_store", "clock"):
        return port
    return TracedPort(port_name, adapter_name, port)


def agent_tool_span(tool: str) -> Any:
    """Track 2 wraps each agent tool call in `with otel.agent_tool_span(name):` to get an `agent.tool.<name>` span."""
    return tracer().start_as_current_span(f"agent.tool.{tool}", attributes={"tool": tool})

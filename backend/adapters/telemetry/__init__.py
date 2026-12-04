"""Telemetry adapters. REGISTRY keys are '<port>:<adapter>' because one package serves three ports."""

from .fixture_query import FixtureLogs, FixtureMetrics, FixtureTraces
from .live import LokiLogs, PrometheusMetrics, TempoTraces

REGISTRY: dict = {
    "metrics:fixture": lambda cfg, audit_store=None, **_: FixtureMetrics(audit_store),
    "logs:fixture": lambda cfg, audit_store=None, **_: FixtureLogs(audit_store),
    "traces:fixture": lambda cfg, audit_store=None, **_: FixtureTraces(audit_store),
    "metrics:prometheus": lambda cfg, **_: PrometheusMetrics(cfg.adapters.endpoints["prometheus"]),
    "logs:loki": lambda cfg, **_: LokiLogs(cfg.adapters.endpoints["loki"]),
    "traces:tempo": lambda cfg, **_: TempoTraces(cfg.adapters.endpoints["tempo"]),
}

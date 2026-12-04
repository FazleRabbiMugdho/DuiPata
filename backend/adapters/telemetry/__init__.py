"""Telemetry adapters. REGISTRY keys are '<port>:<adapter>' because one package serves three ports."""

from .fixture_query import FixtureLogs, FixtureMetrics, FixtureTraces

REGISTRY: dict = {
    "metrics:fixture": lambda cfg, audit_store=None, **_: FixtureMetrics(audit_store),
    "logs:fixture": lambda cfg, audit_store=None, **_: FixtureLogs(audit_store),
    "traces:fixture": lambda cfg, audit_store=None, **_: FixtureTraces(audit_store),
}

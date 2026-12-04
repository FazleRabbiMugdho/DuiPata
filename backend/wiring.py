"""Composition root: builds every port from config/adapters.yaml. Swapping an adapter is a config change."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from adapters import changes, clock, notification, reasoning, remediation, resilience, store, telemetry
from core.config import ConfigBundle, adapter_options, load_config
from core.pipeline import PipelineRunner, Ports, Stage
from observability import otel

REGISTRIES: dict[str, tuple[dict[str, Any], str]] = {
    # port -> (registry, key template); telemetry holds three ports, so its keys are "<port>:<adapter>"
    "metrics": (telemetry.REGISTRY, "metrics:{}"),
    "logs": (telemetry.REGISTRY, "logs:{}"),
    "traces": (telemetry.REGISTRY, "traces:{}"),
    "changes": (changes.REGISTRY, "{}"),
    "remediation": (remediation.REGISTRY, "{}"),
    "reasoning": (reasoning.REGISTRY, "{}"),
    "notification": (notification.REGISTRY, "{}"),
    "audit_store": (store.REGISTRY, "{}"),
    "clock": (clock.REGISTRY, "{}"),
}
OWNERS = {
    "metrics": "T1",
    "logs": "T1",
    "traces": "T1",
    "changes": "T2",
    "reasoning": "T2",
    "remediation": "T3",
    "notification": "T3",
}


class AdapterNotBuilt:
    """Placeholder for a valid adapter name whose factory a track has not registered yet."""

    def __init__(self, port: str, name: str) -> None:
        self._port, self._name = port, name

    def __getattr__(self, item: str) -> Any:
        if item.startswith("_"):
            raise AttributeError(item)

        def _call(*a: Any, **kw: Any) -> Any:
            raise RuntimeError(
                f"adapter '{self._name}' for port '{self._port}' is owned by {OWNERS.get(self._port, 'a track')} and is not built yet"
            )

        return _call


class UnknownAdapter(ValueError):
    pass


def config_dir() -> Path:
    """DUIPATA_CONFIG_DIR, resolved against the working directory first and the repository root second."""
    p = Path(os.environ.get("DUIPATA_CONFIG_DIR", "config"))
    return (p if p.is_absolute() or p.exists() else Path(__file__).resolve().parents[1] / p).resolve()


def check_choice(port: str, name: str) -> None:
    options = adapter_options()[port]
    if name not in options:
        raise UnknownAdapter(
            f"unknown adapter '{name}' for port '{port}'. Valid options: {', '.join(options)}"
        )


def build_port(port: str, name: str, cfg: ConfigBundle, **deps: Any) -> Any:
    check_choice(port, name)
    registry, tmpl = REGISTRIES[port]
    factory = registry.get(tmpl.format(name))
    adapter = factory(cfg, **deps) if factory else AdapterNotBuilt(port, name)
    cb = cfg.agent.reasoning.circuit_breaker
    guarded = resilience.guard(port, adapter, cb.failures, cb.window_seconds, cb.open_seconds)
    return otel.wrap_port(port, name, guarded)


@dataclass
class App:
    config: ConfigBundle
    ports: Ports
    choices: dict[str, str]

    def runner(self) -> PipelineRunner:
        return otel.instrument_runner(PipelineRunner(build_stages()))


def build_stages() -> dict[str, Stage | list[Stage]]:
    from core.attribute.stage import STAGE as attribute
    from core.collect.stage import STAGE as collect
    from core.correlate.stage import STAGE as correlate
    from core.decide.stage import STAGE as decide
    from core.learn.stage import STAGE as learn
    from core.observe.stage import STAGE as observe
    from core.plan.stage import STAGE as plan
    from core.saga.stage import STAGE as saga
    from core.verify.stage import STAGE as verify

    return {
        "collect": collect,
        "observe": observe,
        "correlate": correlate,
        "attribute": attribute,
        "decide": [decide, plan],
        "remediate": saga,
        "verify": verify,
        "learn": learn,
    }


def build_app(config: ConfigBundle | None = None, overrides: dict[str, str] | None = None) -> App:
    cfg = config or load_config(config_dir())
    choices = {**cfg.adapters.port_choices(), **(overrides or {})}
    # audit_store and clock first: other adapters may take them as dependencies
    ports: dict[str, Any] = {}
    for port in (
        "audit_store",
        "clock",
        "metrics",
        "logs",
        "traces",
        "changes",
        "remediation",
        "reasoning",
        "notification",
    ):
        ports[port] = build_port(
            port, choices[port], cfg, **{k: v for k, v in ports.items() if k in ("audit_store", "clock")}
        )
    return App(config=cfg, ports=Ports(**ports), choices=choices)


_app: App | None = None


def get_app() -> App:
    global _app
    if _app is None:
        _app = build_app()
    return _app


def reload(actor: str = "system") -> App:
    """POST /adapters/reload: re-read config, rebuild every port, record adapter_swapped for each change."""
    global _app
    previous = _app.choices if _app else {}
    new = build_app()
    store_ = new.ports.audit_store
    from core.events import make_event

    for port, name in new.choices.items():
        if previous and previous.get(port) != name:
            store_.append(
                "platform",
                [
                    make_event(
                        "adapter_swapped",
                        "platform",
                        {
                            "port": port,
                            "before": previous.get(port),
                            "after": name,
                            "note": f"{port}: {previous.get(port)} -> {name}",
                            "run_id": None,
                        },
                        actor=actor,
                        role="platform-engineer",
                        decision_source="human_confirmed",
                        config_snapshot_id=new.config.snapshot_id,
                    )
                ],
                expected_seq=store_.last_seq("platform"),
            )
    _app = new
    return new

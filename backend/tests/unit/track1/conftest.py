from __future__ import annotations

from dataclasses import dataclass

import pytest

import wiring
from adapters.fixtures.loader import load_bundle
from core.collect.ingest import ingest
from core.models.ids import new_run_id
from core.observe.stage import observe_run


@dataclass
class World:
    app: wiring.App
    store: object
    run_id: str
    bundle: object

    def observe(self, **kw):
        return observe_run(
            store=self.store, metrics=self.app.ports.metrics, cfg=self.app.config, run_id=self.run_id, **kw
        )


@pytest.fixture()
def make_world(config):
    def build(scenario: str, reading: str = "corrected", cfg=None, variant: str | None = None) -> World:
        app = wiring.build_app(cfg or config, overrides={"audit_store": "sqlite_test", "clock": "fixture"})
        bundle = load_bundle(scenario, reading, variant)
        run_id = new_run_id()
        ingest(app.ports.audit_store, run_id, bundle)
        return World(app, app.ports.audit_store, run_id, bundle)

    return build

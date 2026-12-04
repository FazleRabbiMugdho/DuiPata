from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import wiring
from api.main import create_app


@pytest.fixture()
def client(config, store, clock, monkeypatch):
    from core.pipeline import Ports

    app_ = wiring.App(
        config=config, ports=Ports(audit_store=store, clock=clock), choices=config.adapters.port_choices()
    )
    monkeypatch.setattr(wiring, "_app", app_)
    return TestClient(create_app())


def test_every_section_2_10_path_is_declared(client) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for p in [
        "/healthz",
        "/ready",
        "/me",
        "/roles",
        "/services",
        "/slo",
        "/sli/{service}",
        "/observations",
        "/telemetry/query",
        "/sources",
        "/platform/health",
        "/alerts",
        "/export/openslo/{service}",
        "/export/prometheus-rules/{service}",
        "/incidents/{incident_id}/court",
        "/incidents/{incident_id}/attribution",
        "/incidents/{incident_id}/blast-radius",
        "/incidents/{incident_id}/trajectory",
        "/incidents/{incident_id}/agent/run",
        "/incidents/{incident_id}/agent/takeover",
        "/changes",
        "/revisions",
        "/calibration",
        "/incidents/{incident_id}/pir",
        "/incidents",
        "/incidents/{incident_id}",
        "/incidents/{incident_id}/plans",
        "/incidents/{incident_id}/approvals",
        "/incidents/{incident_id}/actions",
        "/incidents/{incident_id}/verification",
        "/incidents/{incident_id}/closure",
        "/incidents/{incident_id}/reopen",
        "/incidents/{incident_id}/resume",
        "/history/{entity_id}",
        "/autonomy",
        "/kill-switch",
        "/platform/worker",
        "/scenarios",
        "/scenarios/{scenario_id}/replay",
        "/scenarios/reseed",
        "/faults/{name}",
        "/adapters",
        "/adapters/reload",
    ]:
        assert p in paths, p


def test_unbuilt_endpoint_names_its_owner() -> None:
    """A not-built endpoint answers 501 NOT_BUILT naming its track. Tested on a stub route so it stays true as tracks fill in the real ones."""
    from fastapi import FastAPI

    from api import errors

    app = FastAPI()
    errors.install(app)

    @app.get("/stub")
    def stub() -> None:
        raise errors.not_built(3, "GET /stub")

    r = TestClient(app).get("/stub")
    assert r.status_code == 501
    assert r.json()["error"] == "NOT_BUILT" and r.json()["detail"] == {"owner": "T3", "endpoint": "GET /stub"}


def test_role_headers_and_forbidden_names_required_role(client) -> None:
    assert client.get("/me").json() == {
        "role": "sre-oncall",
        "actor": "sre-demo",
        "label": "On-call SRE",
        "may": client.get("/me").json()["may"],
    }
    r = client.put("/slo", json={"yaml": "x"}, headers={"X-DuiPata-Role": "eng-manager"})
    assert r.status_code == 403
    assert r.json()["error"] == "FORBIDDEN" and r.json()["detail"] == {
        "required_role": "platform-engineer",
        "holder_roles": ["eng-manager"],
    }


def test_validation_error_uses_the_error_body(client) -> None:
    r = client.post("/kill-switch", json={})
    assert (
        r.status_code == 422
        and r.json()["error"] == "VALIDATION_FAILED"
        and r.json()["detail"]["field"] == "on"
    )


def test_unknown_role_is_rejected(client) -> None:
    assert client.get("/me", headers={"X-DuiPata-Role": "root"}).status_code == 422


def test_ready_names_the_failing_dependency(client, store) -> None:
    r = client.get("/ready")
    assert r.status_code == 503 and r.json()["detail"]["failing"] == ["worker"]
    from datetime import UTC, datetime

    store.platform_state_set("worker_heartbeat", {"instance": "w", "ts": datetime.now(UTC).isoformat()})
    ok = client.get("/ready")
    assert ok.status_code == 200 and ok.json()["db"] == "ok" and ok.json()["migrations"] == "head"


def test_healthz_reports_instance_header(client) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200 and r.headers["x-duipata-instance"] and r.headers["x-request-id"]

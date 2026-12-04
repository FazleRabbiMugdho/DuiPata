"""The shipped infra files parse and say what R13 requires."""

from __future__ import annotations

import json
from pathlib import Path

import yaml

INFRA = Path(__file__).resolve().parents[4] / "infra"


def rules():
    doc = yaml.safe_load((INFRA / "prometheus" / "rules" / "duipata.yml").read_text(encoding="utf-8"))
    return {r["alert"]: r for g in doc["groups"] for r in g["rules"] if "alert" in r}


def test_the_three_alerts_the_watchdog_and_the_own_slo_rules_exist_with_recovery_text() -> None:
    r = rules()
    assert {
        "DuiPataBurnPage",
        "DuiPataWorkerStalled",
        "DuiPataSelfHealRevert",
        "DuiPataWatchdog",
        "DuiPataOwnSloBurn",
    } <= set(r)
    for name in ("DuiPataBurnPage", "DuiPataWorkerStalled", "DuiPataSelfHealRevert"):
        assert r[name]["annotations"]["recovery"] and r[name]["annotations"]["evidence"] and r[name]["expr"]
    assert r["DuiPataWorkerStalled"]["for"] == "30s" and r["DuiPataWatchdog"]["expr"] == "vector(1)"
    assert "and on(service)" in r["DuiPataBurnPage"]["expr"] and ">= 14.4" in r["DuiPataBurnPage"]["expr"]


def test_the_rule_thresholds_match_the_config() -> None:
    cfg = yaml.safe_load((INFRA.parent / "config" / "slo.yaml").read_text(encoding="utf-8"))["alerts"]
    expr = rules()["DuiPataWorkerStalled"]["expr"]
    assert f"> {cfg['heartbeat_max_age_s']}" in expr and f"> {cfg['queue_max_age_s']}" in expr


def test_the_grafana_dashboard_is_provisioned_and_valid() -> None:
    d = json.loads(
        (INFRA / "grafana" / "provisioning" / "dashboards" / "duipata.json").read_text(encoding="utf-8")
    )
    assert d["uid"] == "duipata-overview" and len(d["panels"]) >= 10
    exprs = " ".join(t["expr"] for p in d["panels"] for t in p["targets"])
    assert all(
        name in exprs
        for name in (
            "duipata_sli_burn",
            "duipata_outbox_depth",
            "duipata_worker_heartbeat_timestamp",
            "ALERTS",
        )
    )
    prov = yaml.safe_load(
        (INFRA / "grafana" / "provisioning" / "dashboards" / "dashboards.yaml").read_text(encoding="utf-8")
    )
    assert prov["providers"][0]["options"]["path"].endswith("/dashboards")


def test_the_collector_exposes_a_health_check_and_scrapes_duipata() -> None:
    c = yaml.safe_load((INFRA / "otel-collector.yaml").read_text(encoding="utf-8"))
    assert c["extensions"]["health_check"]["endpoint"].endswith(":13133") and c["service"]["extensions"] == [
        "health_check"
    ]
    assert "prometheus" in c["service"]["pipelines"]["metrics"]["receivers"]
    assert {"memory_limiter", "batch", "resource", "transform", "tail_sampling"} <= set(c["processors"])

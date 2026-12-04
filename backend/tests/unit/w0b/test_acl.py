from __future__ import annotations

from datetime import UTC, datetime

import pytest

from adapters.fixtures import acl


def test_envoy_cluster_strings_parse_to_the_service() -> None:
    assert (
        acl.normalise_service("outbound|8080||ledger-service.payments.svc.cluster.local") == "ledger-service"
    )
    assert acl.normalise_service("inbound|8080||payments-api.payments.svc.cluster.local") == "payments-api"


@pytest.mark.parametrize(
    ("raw", "want"),
    [
        ("Ledger_Service", "ledger-service"),
        ("ledger-service.payments", "ledger-service"),
        ("ledger-service.payments.svc.cluster.local", "ledger-service"),
        ("fx-rates-cache", "fx-rates-cache"),
    ],
)
def test_service_identity_is_exact_after_normalisation(raw, want) -> None:
    assert acl.normalise_service(raw) == want


def test_similar_names_never_merge() -> None:
    assert acl.normalise_service("fx-rates-service") != acl.normalise_service("fx-rates-cache")
    assert acl.normalise_service("fx-rates") not in (
        acl.normalise_service("fx-rates-service"),
        acl.normalise_service("fx-rates-cache"),
    )


def test_rewrite_leaves_a_note_only_when_something_changed() -> None:
    notes: list[str] = []
    assert acl.rewrite_service("ledger-service", notes) == "ledger-service" and notes == []
    acl.rewrite_service("Ledger_Service", notes)
    assert notes == ["service normalised: Ledger_Service -> ledger-service"]


def test_timestamps_any_offset_to_utc_and_naive_is_refused() -> None:
    assert acl.parse_ts("2026-12-03T02:05:00+06:00") == datetime(2026, 12, 2, 20, 5, tzinfo=UTC)
    assert acl.parse_ts("2026-12-02T20:05:00Z") == datetime(2026, 12, 2, 20, 5, tzinfo=UTC)
    assert acl.parse_ts("1796240400000000000").year == 2026
    with pytest.raises(ValueError):
        acl.parse_ts("2026-12-03T02:05:00")


def test_otlp_spans_flatten_kinds_status_attributes_and_legacy_status_code() -> None:
    otlp = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [{"key": "service.name", "value": {"stringValue": "Payments_API"}}]
                },
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "t1",
                                "spanId": "s1",
                                "parentSpanId": "",
                                "name": "POST",
                                "kind": 3,
                                "startTimeUnixNano": "1796240400000000000",
                                "endTimeUnixNano": "1796240400040000000",
                                "status": {"code": 2},
                                "attributes": [
                                    {"key": "http.status_code", "value": {"intValue": "503"}},
                                    {"key": "ok", "value": {"boolValue": True}},
                                ],
                            }
                        ]
                    }
                ],
            }
        ]
    }
    [s] = acl.flatten_spans(otlp)
    assert (s["kind"], s["status"], s["service"], s["parent_span_id"]) == (
        "CLIENT",
        "ERROR",
        "payments-api",
        None,
    )
    assert s["attributes"]["http.response.status_code"] == 503 and s["attributes"]["ok"] is True
    assert any("http.status_code -> http.response.status_code" in n for n in s["acl_notes"])
    assert any("Payments_API -> payments-api" in n for n in s["acl_notes"])


def test_stable_status_code_is_never_overwritten() -> None:
    notes: list[str] = []
    out = acl.span_attributes({"http.status_code": 500, "http.response.status_code": 503}, notes)
    assert out["http.response.status_code"] == 503 and notes == []


def test_legacy_service_name_label_maps_to_service_name_on_logs() -> None:
    otlp = {
        "resourceLogs": [
            {
                "resource": {"attributes": []},
                "scopeLogs": [
                    {
                        "logRecords": [
                            {
                                "timeUnixNano": "1796240400000000000",
                                "severityText": "WARN",
                                "body": {"stringValue": "x"},
                                "attributes": [
                                    {"key": "Service_Name", "value": {"stringValue": "payments-api"}}
                                ],
                            }
                        ]
                    }
                ],
            }
        ]
    }
    [log] = acl.flatten_logs(otlp)
    assert log["service"] == "payments-api" and "Service_Name" not in log["attributes"]
    assert "label normalised: Service_Name -> service.name" in log["acl_notes"]


def test_part1_log_message_json_is_parsed_and_bad_json_is_tolerated() -> None:
    assert (
        acl.parse_log_message('{"lib":"envoy-proxy","msg":"m","upstream":"ledger-service","code":503}')[
            "code"
        ]
        == 503
    )
    assert acl.parse_log_message("not json") == {} and acl.parse_log_message("[1]") == {}

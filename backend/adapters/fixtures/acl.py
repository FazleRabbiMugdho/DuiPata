"""Anti-Corruption Layer: vendor and fixture shapes become DuiPata's stable telemetry types, here and nowhere else.

Every rewrite is appended to the record's `acl_notes`, so the UI can say "label normalised: Service_Name -> service.name".
Identity is exact after normalisation: fx-rates-service and fx-rates-cache never merge, and nothing is fuzzy-matched.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

SPAN_KIND = {0: "INTERNAL", 1: "INTERNAL", 2: "SERVER", 3: "CLIENT", 4: "PRODUCER", 5: "CONSUMER"}
STATUS_CODE = {0: "UNSET", 1: "OK", 2: "ERROR"}
SERVICE_KEYS = ("service.name", "Service_Name", "service_name")
_ENVOY = re.compile(r"^(?:outbound|inbound)\|\d+\|[^|]*\|(?P<host>[^|]+)$")


def parse_ts(value: str | int | float | datetime) -> datetime:
    """ISO 8601 with any offset (or Z), or epoch nanoseconds/seconds. Always returns aware UTC."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
        n = int(value)
        dt = datetime.fromtimestamp(n / 1e9 if n > 1e14 else n, tz=UTC)
    else:
        text = value.strip()
        dt = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith("Z") else text)
    if dt.tzinfo is None:
        raise ValueError(f"timestamp has no offset, refusing to guess a timezone: {value!r}")
    return dt.astimezone(UTC)


def normalise_service(raw: str | None) -> str | None:
    """'Ledger_Service' -> 'ledger-service'; 'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'."""
    if raw is None:
        return None
    name = raw.strip()
    m = _ENVOY.match(name)
    if m:
        name = m.group("host")
    name = name.lower().replace("_", "-")
    return name.split(".", 1)[0]


def rewrite_service(raw: str | None, notes: list[str], label: str = "service") -> str | None:
    out = normalise_service(raw)
    if raw is not None and out != raw:
        notes.append(f"{label} normalised: {raw} -> {out}")
    return out


def otlp_value(v: dict[str, Any]) -> Any:
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "arrayValue" in v:
        return [otlp_value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return {kv["key"]: otlp_value(kv["value"]) for kv in v["kvlistValue"].get("values", [])}
    return None


def otlp_attrs(attrs: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {a["key"]: otlp_value(a.get("value", {})) for a in attrs or []}


def span_attributes(attrs: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """Copy legacy http.status_code into http.response.status_code when the stable name is absent."""
    out = dict(attrs)
    if "http.status_code" in out and "http.response.status_code" not in out:
        out["http.response.status_code"] = out["http.status_code"]
        notes.append("attribute normalised: http.status_code -> http.response.status_code")
    return out


def flatten_spans(otlp: dict[str, Any]) -> list[dict[str, Any]]:
    """OTLP resourceSpans -> flat dicts ready for TraceSpan. Resource service.name is applied to every span."""
    out: list[dict[str, Any]] = []
    for rs in otlp.get("resourceSpans", []):
        res = otlp_attrs(rs.get("resource", {}).get("attributes"))
        for ss in rs.get("scopeSpans", []):
            for sp in ss.get("spans", []):
                notes: list[str] = []
                attrs = span_attributes(otlp_attrs(sp.get("attributes")), notes)
                raw_service = next((res[k] for k in SERVICE_KEYS if k in res), None) or next(
                    (attrs[k] for k in SERVICE_KEYS if k in attrs), None
                )
                service = rewrite_service(raw_service, notes) or "unknown"
                out.append(
                    {
                        "id": f"SPN-{sp['spanId']}",
                        "trace_id": sp["traceId"],
                        "span_id": sp["spanId"],
                        "parent_span_id": sp.get("parentSpanId") or None,
                        "service": service,
                        "name": sp.get("name", ""),
                        "kind": SPAN_KIND.get(int(sp.get("kind", 0)), "INTERNAL"),
                        "status": STATUS_CODE.get(int(sp.get("status", {}).get("code", 0)), "UNSET"),
                        "start": parse_ts(sp["startTimeUnixNano"]) if sp.get("startTimeUnixNano") else None,
                        "end": parse_ts(sp["endTimeUnixNano"]) if sp.get("endTimeUnixNano") else None,
                        "attributes": attrs,
                        "acl_notes": notes,
                    }
                )
    return out


def flatten_logs(otlp: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    n = 0
    for rlog in otlp.get("resourceLogs", []):
        res = otlp_attrs(rlog.get("resource", {}).get("attributes"))
        for sl in rlog.get("scopeLogs", []):
            for rec in sl.get("logRecords", []):
                n += 1
                notes: list[str] = []
                attrs = otlp_attrs(rec.get("attributes"))
                raw_service = next((res[k] for k in SERVICE_KEYS if k in res), None)
                for key in ("Service_Name", "service_name"):
                    if key in attrs:
                        val = attrs.pop(key)
                        notes.append(f"label normalised: {key} -> service.name")
                        raw_service = raw_service or val
                body = rec.get("body", {})
                msg = otlp_value(body) if isinstance(body, dict) else str(body)
                out.append(
                    {
                        "id": f"LOG-OTLP-{n:03d}",
                        "timestamp": parse_ts(rec["timeUnixNano"]),
                        "service": rewrite_service(raw_service, notes) or "unknown",
                        "severity": (rec.get("severityText") or "INFO").upper(),
                        "message": str(msg),
                        "trace_id": rec.get("traceId") or None,
                        "attributes": attrs,
                        "structured": parse_log_message(str(msg)),
                        "acl_notes": notes,
                    }
                )
    return out


def parse_log_message(message: str) -> dict[str, Any]:
    """Part I log `message` is the proxy library's JSON string: {lib, msg, upstream, code}. Raw text is kept elsewhere."""
    try:
        data = json.loads(message)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}

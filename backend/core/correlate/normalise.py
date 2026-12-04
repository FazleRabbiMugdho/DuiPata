"""Entity identity for services and objects. Exact after normalisation, never fuzzy: fx-rates-service != fx-rates-cache."""

from __future__ import annotations

import re

_ENVOY = re.compile(r"^(?:outbound|inbound)\|\d+\|[^|]*\|(?P<host>[^|]+)$")


def normalise_service(raw: str | None) -> str | None:
    """'Ledger_Service' -> 'ledger-service'; 'outbound|8080||ledger-service.payments.svc.cluster.local' -> 'ledger-service'."""
    if raw is None:
        return None
    name = raw.strip()
    m = _ENVOY.match(name)
    if m:
        name = m.group("host")
    return name.lower().replace("_", "-").split(".", 1)[0]


def same_entity(a: str | None, b: str | None) -> bool:
    """True only when both normalise to the identical name. There is no similarity score anywhere."""
    na, nb = normalise_service(a), normalise_service(b)
    return na is not None and na == nb


def callee_of(attributes: dict) -> str | None:
    """The service a CLIENT span called: server.address, else the upstream cluster."""
    for key in ("server.address", "upstream_cluster", "peer.service"):
        if attributes.get(key):
            return normalise_service(str(attributes[key]))
    return None

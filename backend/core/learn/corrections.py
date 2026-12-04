"""Operator corrections store & pattern-key matching (R14): never keys on record IDs."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from core.events import EventBase, make_event
from core.models.learn import Correction

_B32 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"


def _new_correction_id() -> str:
    return "COR-" + "".join(secrets.choice(_B32) for _ in range(6))


BST = UTC  # formatting converts UTC -> +06:00 explicitly


def pattern_key_for(mechanism: str, object_kind: str, field: str | None) -> str:
    return f"{mechanism}|{object_kind}|{field or '*'}"


def format_bst(dt: datetime | None) -> str:
    if dt is None:
        return "unknown"
    aware = dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    bst_dt = aware.astimezone(UTC) + timedelta(hours=6)
    return bst_dt.strftime("%Y-%m-%d %H:%M:%S BST")


def load_corrections(audit_store: Any) -> list[Correction]:
    """Reconstruct Correction records from correction_recorded events in AuditStore."""
    if audit_store is None:
        return []
    events = audit_store.read_type("correction_recorded", limit=500)
    out: list[Correction] = []
    seen: set[str] = set()
    for ev in reversed(events):  # chronological order
        p = ev.payload
        cid = str(p.get("correction_id") or p.get("id") or "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(
            Correction(
                id=cid,
                incident_id=str(p.get("incident_id", "INC-UNKNOWN")),
                kind=p.get("kind", "attribution_override"),
                pattern_key=str(p.get("pattern_key", "*|*|*")),
                before=dict(p.get("before") or {}),
                after=dict(p.get("after") or {}),
                rationale=str(p.get("rationale", "")),
                actor=ev.actor,
                role=ev.role,
            )
        )
    return out


def build_correction_event(
    *,
    incident_id: str,
    kind: str,
    mechanism: str,
    object_kind: str,
    field: str | None,
    before: dict[str, Any],
    after: dict[str, Any],
    rationale: str,
    actor: str,
    role: str,
    run_id: str | None = None,
    config_snapshot_id: str | None = None,
) -> tuple[Correction, EventBase]:
    cid = _new_correction_id()
    pk = pattern_key_for(mechanism, object_kind, field)
    corr = Correction(
        id=cid,
        incident_id=incident_id,
        kind=kind,  # type: ignore[arg-type]
        pattern_key=pk,
        before=before,
        after=after,
        rationale=rationale,
        actor=actor,
        role=role,
    )
    ev = make_event(
        "correction_recorded",
        f"incident:{incident_id}",
        {
            "run_id": run_id,
            "incident_id": incident_id,
            "correction_id": cid,
            "kind": kind,
            "pattern_key": pk,
            "before": before,
            "after": after,
            "rationale": rationale,
            "note": f"correction {cid} ({pk}): {rationale}",
        },
        actor=actor,
        role=role,
        decision_source="human_confirmed",
        config_snapshot_id=config_snapshot_id,
    )
    return corr, ev


def correction_reuse_banner(corr: Correction, recorded_ts: datetime | None = None) -> str:
    ts_txt = f" ({format_bst(recorded_ts)})" if recorded_ts else ""
    return f"reused correction {corr.id} from {corr.incident_id}{ts_txt} [{corr.pattern_key}]"

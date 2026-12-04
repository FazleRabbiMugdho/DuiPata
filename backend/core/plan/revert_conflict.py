"""Detect when a plain git revert would discard a later EMERGENCY-/CHG- commit (R11, gitops-revert-conflict)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from core.config import ConfigBundle
from core.models.attribution import Attribution
from core.models.telemetry import ChangeEvent
from core.safety.guards.helpers import target_change_events


@dataclass
class RevertConflictResult:
    has_conflict: bool = False
    preserved_commits: list[str] = field(default_factory=list)
    preserved_records: list[str] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    reason: str = ""


def detect_revert_conflict(
    target: str,
    attribution: Attribution | None,
    change_events: list[ChangeEvent],
    config: ConfigBundle,
    declared_pattern: str | None = None,
) -> RevertConflictResult:
    if attribution is None or attribution.change_event is None:
        return RevertConflictResult()

    attr_ev = attribution.change_event
    safety = config.slo.safety
    em_pat = re.compile(declared_pattern or safety.emergency_pattern)
    chg_pat = re.compile(safety.change_record_pattern)

    relevant = target_change_events(target, change_events, attr_ev)
    attr_ts = attr_ev.last_touch() or datetime.min.replace(tzinfo=UTC)

    preserved_commits: list[str] = []
    preserved_records: list[str] = []
    for ev in relevant:
        if ev.id == attr_ev.id or (attr_ev.commit_sha and ev.commit_sha == attr_ev.commit_sha):
            continue
        ev_ts = ev.last_touch()
        if ev_ts is None or ev_ts <= attr_ts:
            continue
        is_em = bool(ev.is_emergency or (ev.message and em_pat.search(ev.message)))
        rec = ev.change_record
        if not rec and ev.message:
            m = chg_pat.search(ev.message)
            if m:
                rec = m.group(0)
        if is_em or rec:
            if ev.commit_sha:
                preserved_commits.append(ev.commit_sha)
            if rec:
                preserved_records.append(rec)

    fields_to_restore: list[dict[str, Any]] = []
    if attribution.fields:
        for fc in attribution.fields:
            if fc.field:
                fields_to_restore.append(
                    {
                        "field": fc.field,
                        "from_value": str(fc.current_value) if fc.current_value is not None else "",
                        "to_value": str(fc.previous_value) if fc.previous_value is not None else "",
                    }
                )
    elif attr_ev.field:
        fields_to_restore.append(
            {
                "field": attr_ev.field,
                "from_value": str(attr_ev.current_value) if attr_ev.current_value is not None else "",
                "to_value": str(attr_ev.previous_value) if attr_ev.previous_value is not None else "",
            }
        )

    if not preserved_commits and not preserved_records:
        return RevertConflictResult(has_conflict=False, fields=fields_to_restore)

    refs = ", ".join(preserved_records or preserved_commits)
    return RevertConflictResult(
        has_conflict=True,
        preserved_commits=preserved_commits,
        preserved_records=preserved_records,
        fields=fields_to_restore,
        reason=(
            f"plain git revert of {attr_ev.commit_sha or attr_ev.id} would undo later emergency change "
            f"({refs}) on {target}; rewritten to field-level change touching only the faulty field(s)"
        ),
    )

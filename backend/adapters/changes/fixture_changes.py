"""Fixture ChangeEvent adapter: reads all four sources (git, gitops, k8s_audit, feature_flag) from AuditStore or bundle."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from core.attribute.authorship import normalize_object_identity
from core.config import ConfigBundle
from core.models.telemetry import ChangeEvent


class FixtureChangeAdapter:
    def __init__(self, cfg: ConfigBundle, audit_store: Any = None) -> None:
        self.cfg = cfg
        self.audit_store = audit_store

    def _all_changes(self, run_id: str | None = None) -> list[ChangeEvent]:
        if self.audit_store is None:
            return []
        target_runs: list[str] = []
        if run_id:
            target_runs = [run_id]
        else:
            # Discover recent run_ids from incident projections or scenario_replay_requested events
            for inc in self.audit_store.projection("incidents"):
                if inc.get("run_id") and inc["run_id"] not in target_runs:
                    target_runs.append(str(inc["run_id"]))
            for ev in self.audit_store.read_type("scenario_replay_requested", limit=50):
                rid = ev.payload.get("run_id")
                if rid and rid not in target_runs:
                    target_runs.append(str(rid))

        out: list[ChangeEvent] = []
        seen: set[str] = set()
        for rid in target_runs:
            rows = self.audit_store.query_observations(rid, "change", {"limit": 1000})
            for r in rows:
                payload = r.get("payload") if isinstance(r.get("payload"), dict) else r
                ce = ChangeEvent.model_validate(payload)
                if ce.id not in seen:
                    seen.add(ce.id)
                    out.append(ce)
        return out

    def list_changes(
        self,
        start: datetime,
        end: datetime,
        sources: list[str] | None = None,
        object: str | None = None,
        run_id: str | None = None,
    ) -> list[ChangeEvent]:
        s_utc = start.astimezone(UTC) if start.tzinfo else start.replace(tzinfo=UTC)
        e_utc = end.astimezone(UTC) if end.tzinfo else end.replace(tzinfo=UTC)
        src_set = set(sources) if sources else None
        out: list[ChangeEvent] = []
        for ce in self._all_changes(run_id=run_id):
            if src_set and ce.source not in src_set:
                continue
            ts = ce.last_touch()
            if ts is not None and (ts < s_utc or ts > e_utc):
                continue
            if object:
                kind, name = normalize_object_identity(ce)
                full = f"{kind}/{name}"
                if object not in (full, name, ce.path or ""):
                    continue
            out.append(ce)
        out.sort(key=lambda c: c.last_touch() or datetime.min.replace(tzinfo=UTC))
        return out

    def get_revision(self, revision_id: str, run_id: str | None = None) -> ChangeEvent | None:
        for ce in self._all_changes(run_id=run_id):
            if ce.id == revision_id or ce.commit_sha == revision_id:
                return ce
        return None

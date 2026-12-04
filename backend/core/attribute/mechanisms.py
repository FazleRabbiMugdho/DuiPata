"""Mechanism catalogue lookup and field-glob matching (reads config/mechanisms.yaml only)."""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatch
from typing import Any


@dataclass(frozen=True)
class PredictedSignalSpec:
    signal: str
    kind: str  # metric | log | span | status | flag
    selector: dict[str, Any]
    expect: str
    value: str
    required: bool = True
    part1_required: bool | None = None
    check_proxy_stats_matcher: bool = False
    description: str = ""


@dataclass(frozen=True)
class MechanismSpec:
    id: str
    title: str
    explains_fields: list[str] = field(default_factory=list)
    predicted_signals: list[PredictedSignalSpec] = field(default_factory=list)
    contradicted_when: dict[str, Any] = field(default_factory=dict)


def load_mechanisms(mechanisms_cfg: Any) -> dict[str, MechanismSpec]:
    raw_list = list(getattr(mechanisms_cfg, "mechanisms", []) or [])
    out: dict[str, MechanismSpec] = {}
    for item in raw_list:
        signals = [
            PredictedSignalSpec(
                signal=s["signal"],
                kind=s["kind"],
                selector=dict(s.get("selector") or {}),
                expect=s.get("expect", "present"),
                value=str(s.get("value", "")),
                required=bool(s.get("required", True)),
                part1_required=s.get("part1_required"),
                check_proxy_stats_matcher=bool(s.get("check_proxy_stats_matcher", False)),
                description=s.get("description", ""),
            )
            for s in item.get("predicted_signals", [])
        ]
        spec = MechanismSpec(
            id=item["id"],
            title=item.get("title", item["id"]),
            explains_fields=list(item.get("explains_fields", [])),
            predicted_signals=signals,
            contradicted_when=dict(item.get("contradicted_when") or {}),
        )
        out[spec.id] = spec
    return out


def match_mechanisms_for_field(field_name: str | None, catalogue: dict[str, MechanismSpec]) -> list[str]:
    if not field_name:
        return []
    matches: list[str] = []
    for mid, spec in catalogue.items():
        if any(
            fnmatch(field_name, pat) or field_name.endswith(pat.lstrip("*.")) for pat in spec.explains_fields
        ):
            matches.append(mid)
    return matches


def min_support_for_mechanism(spec: MechanismSpec, mechanisms_cfg: Any) -> dict[str, int]:
    """Effective min_support capped to signal kinds that the mechanism actually predicts."""
    raw = dict(getattr(mechanisms_cfg, "min_support", None) or {"metric": 1, "log": 1, "span": 1})
    predicted_kinds = {s.kind for s in spec.predicted_signals}
    return {k: (int(v) if k in predicted_kinds else 0) for k, v in raw.items()}

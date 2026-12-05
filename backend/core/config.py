"""Typed config (§4.0.3) and snapshot hashing. Every threshold the logic uses is read from here."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, get_args

import yaml
from pydantic import Field

from .events import EventBase, make_event
from .models.base import DModel, LooseModel


class LatencySli(DModel):
    enabled: bool = True
    threshold_ms: int
    objective: float


class MerchantSli(DModel):
    enabled: bool = True
    label: str
    objective: float
    min_events: int


class ServiceSlo(DModel):
    edge_path: bool = False
    measured_at: str | None = None
    objective: float
    window_days: int
    budgeting_method: Literal["occurrences", "timeslices"] = "occurrences"
    timeslice_minutes: int = 1
    timeslice_good_threshold: float = 0.999
    min_events_for_paging: int = 100
    latency_sli: LatencySli | None = None
    merchant_sli: MerchantSli | None = None


class ExclusionSpec(DModel):
    id: str
    enabled: bool = True
    explain: str
    match: dict[str, Any]


class LadderTier(DModel):
    tier: int
    long: str
    short: str
    factor: float
    action: Literal["page", "ticket"]


class SafetyCfg(DModel):
    human_change_hold_minutes: int
    emergency_pattern: str
    change_record_pattern: str
    bot_principals: list[str]
    self_heal_source: str


class VerificationCfg(DModel):
    hold_minutes: int
    max_failed_verifications: int


class GroupingCfg(DModel):
    alert_storm_window_seconds: int


class TimezoneCfg(DModel):
    store: str
    display: str
    label: str


class CorrelateCfg(DModel):
    lookback_hours: int = 72  # how far back Correlate searches for changes (R9)


class CollectCfg(DModel):
    poll_seconds: int = 5  # health polling of the telemetry sources (R7)
    degraded_after_failures: int = 1
    down_after_failures: int = 3


class AlertsCfg(DModel):
    """The three 14B alerts (R13). Every number the evaluator uses is here."""

    heartbeat_max_age_s: int = 15
    queue_max_age_s: int = 60
    stalled_for_s: int = 30
    self_heal_window_s: int = 300
    evaluate_every_s: int = 15
    own_slo_objective: float = 0.99  # DuiPata's own SLO: share of API requests that are not 5xx


class SloConfig(DModel):
    services: dict[str, ServiceSlo]
    reading_default: Literal["corrected", "part1"]
    history_assumption: Literal["sustained", "clean"]
    dual_path_tolerance_pp: float
    exclusions: list[ExclusionSpec]
    burn_rate_ladder: list[LadderTier]
    safety: SafetyCfg
    verification: VerificationCfg
    grouping: GroupingCfg
    timezone: TimezoneCfg
    correlate: CorrelateCfg = CorrelateCfg()
    collect: CollectCfg = CollectCfg()
    alerts: AlertsCfg = AlertsCfg()


class CircuitBreakerCfg(DModel):
    failures: int
    window_seconds: int
    open_seconds: int
    fallback: str


class ReasoningCfg(LooseModel):
    adapter: Literal["llm", "rules", "fault"]
    llm: dict[str, Any]
    groq: dict[str, Any]
    openrouter: dict[str, Any] = {}
    fault: dict[str, Any]
    circuit_breaker: CircuitBreakerCfg
    prompts: dict[str, str]


class AutonomyCfg(DModel):
    default: Literal["L0", "L1", "L2", "L3"]
    per_action: dict[str, Literal["L0", "L1", "L2", "L3"]]
    kill_switch: bool = False


class ToolsCfg(DModel):
    read: list[str]
    propose: list[str]
    write: list[str]


class BudgetsCfg(DModel):
    max_agent_steps: int
    max_tool_calls: int
    max_tokens: int
    max_wall_clock_seconds: int
    max_identical_plans: int
    max_actions_per_hour: int
    max_queries_per_cycle: int


class ApprovalsCfg(DModel):
    timeout_minutes: int
    demo_timeout_seconds: int
    on_timeout: Literal["escalate"]
    approver_roles: dict[str, str]


class AgentConfig(DModel):
    reasoning: ReasoningCfg
    autonomy: AutonomyCfg
    tools: ToolsCfg
    budgets: BudgetsCfg
    approvals: ApprovalsCfg


class AdaptersConfig(DModel):
    metrics: Literal["fixture", "prometheus"]
    logs: Literal["fixture", "loki"]
    traces: Literal["fixture", "tempo"]
    changes: Literal["fixture", "git_local"]
    remediation: Literal["simulated", "git_pr"]
    reasoning: Literal["llm", "rules", "fault"]
    notification: Literal["log", "webhook_local"]
    audit_store: Literal["postgres", "sqlite_test"]
    clock: Literal["fixture", "system"]
    endpoints: dict[str, str] = Field(default_factory=dict)

    def port_choices(self) -> dict[str, str]:
        d = self.model_dump()
        d.pop("endpoints")
        return d


class SafetyChainConfig(DModel):
    chain: list[str]
    pre_gate: list[str]


class LadderLevel(DModel):
    action: str
    level: int
    idempotency: Literal["idempotent", "non_idempotent", "irreversible"]
    reversible: bool
    scope: str
    via: str | None = None
    hold: bool = False


class LadderConfig(DModel):
    levels: list[LadderLevel]
    forbidden_first_step: list[str]
    max_blast_services: int


class MechanismsConfig(LooseModel):
    mechanisms: list[dict[str, Any]] = Field(default_factory=list)


CONFIG_FILES: dict[str, tuple[str, type]] = {
    "slo": ("slo.yaml", SloConfig),
    "agent": ("agent.yaml", AgentConfig),
    "adapters": ("adapters.yaml", AdaptersConfig),
    "safety_chain": ("safety_chain.yaml", SafetyChainConfig),
    "ladder": ("ladder.yaml", LadderConfig),
    "mechanisms": ("mechanisms.yaml", MechanismsConfig),
}


@dataclass(frozen=True)
class ConfigSnapshot:
    id: str
    sha256: str
    kind: str
    yaml: str


@dataclass
class ConfigBundle:
    slo: SloConfig
    agent: AgentConfig
    adapters: AdaptersConfig
    safety_chain: SafetyChainConfig
    ladder: LadderConfig
    mechanisms: MechanismsConfig
    snapshots: dict[str, ConfigSnapshot] = field(default_factory=dict)
    snapshot_id: str = ""

    def snapshot_events(self, actor: str = "system") -> list[EventBase]:
        """config_snapshot_loaded events; the caller appends them (core never writes)."""
        return [
            make_event(
                "config_snapshot_loaded",
                "platform",
                {"kind": k, "snapshot": s.id, "sha256": s.sha256, "run_id": None, "note": f"{k} loaded"},
                actor=actor,
                config_snapshot_id=self.snapshot_id,
            )
            for k, s in self.snapshots.items()
        ]


def snapshot_of(kind: str, text: str) -> ConfigSnapshot:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return ConfigSnapshot(id=f"CFG-SNAP-{digest[:12]}", sha256=digest, kind=kind, yaml=text)


def parse_text(kind: str, text: str) -> Any:
    _, model = CONFIG_FILES[kind]
    return model.model_validate(yaml.safe_load(text) or {})


def load_config(config_dir: str | Path) -> ConfigBundle:
    root = Path(config_dir)
    parsed: dict[str, Any] = {}
    snaps: dict[str, ConfigSnapshot] = {}
    for kind, (fname, _) in CONFIG_FILES.items():
        text = (root / fname).read_text(encoding="utf-8")
        parsed[kind] = parse_text(kind, text)
        snaps[kind] = snapshot_of(kind, text)
    combined = "".join(snaps[k].sha256 for k in sorted(snaps))
    bundle_id = snapshot_of("bundle", combined).id
    return ConfigBundle(**parsed, snapshots=snaps, snapshot_id=bundle_id)


def adapter_options() -> dict[str, list[str]]:
    """Valid adapter names per port, read from the AdaptersConfig Literal types (config-only swap, §19)."""
    out: dict[str, list[str]] = {}
    for name, field_ in AdaptersConfig.model_fields.items():
        if name != "endpoints":
            out[name] = list(get_args(field_.annotation))
    return out


def with_slo(bundle: ConfigBundle, slo_yaml: str) -> ConfigBundle:
    """A copy of the bundle with a new slo.yaml: new snapshot ids, everything else unchanged (PUT /slo, R8)."""
    snaps = dict(bundle.snapshots)
    snaps["slo"] = snapshot_of("slo", slo_yaml)
    new_id = snapshot_of("bundle", "".join(snaps[k].sha256 for k in sorted(snaps))).id
    return ConfigBundle(
        slo=parse_text("slo", slo_yaml),
        agent=bundle.agent,
        adapters=bundle.adapters,
        safety_chain=bundle.safety_chain,
        ladder=bundle.ladder,
        mechanisms=bundle.mechanisms,
        snapshots=snaps,
        snapshot_id=new_id,
    )

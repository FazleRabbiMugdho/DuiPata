"""Pure domain models. No framework, DB, HTTP, LLM, telemetry, Git or K8s imports."""

from .action import ActionRecord, Approval, Closure, Verification, VerificationWindow
from .agent import GuardrailDecision, ToolCall, TrajectoryStep
from .attribution import (
    Attribution,
    CourtEntry,
    CourtVerdict,
    FieldChange,
    Hypothesis,
    NeedsReview,
    RuledOut,
    SignalCheck,
)
from .base import DModel, LooseModel, utcnow
from .decide import BlastRadius, Severity
from .errors import (
    AiUnavailable,
    ApprovalRequired,
    ControllerConflict,
    DomainError,
    ErrorBody,
    Forbidden,
    IdempotencyKeyReused,
    InvalidTransition,
    KillSwitchActive,
    NotFound,
    ReadOnlyMode,
    RecentHumanChange,
    ValidationFailed,
    VerificationRequired,
)
from .evidence import EvidenceRef, EvidenceSet, Gap
from .ids import (
    ActionId,
    EvidenceId,
    IncidentId,
    PlanId,
    RunId,
    new_action_id,
    new_incident_id,
    new_plan_id,
    new_run_id,
)
from .incident import HistoryEntry, Incident, IncidentDetail
from .learn import CalibrationReport, Correction
from .plan import GuardVerdict, Plan, PlanAction
from .platform import (
    AdapterChoice,
    AdapterMatrix,
    AlertStatus,
    HealthSnapshot,
    ScenarioInfo,
    SourceStatus,
    WorkerStatus,
)
from .slo import BudgetStatus, BurnWindow, ExclusionResult, SliResult, TierDecision
from .telemetry import (
    ChangeEvent,
    CounterSeries,
    LogLine,
    MetricPoint,
    MetricSeries,
    RequestObservation,
    TraceSpan,
)

__all__ = [n for n in dir() if not n.startswith("_")]

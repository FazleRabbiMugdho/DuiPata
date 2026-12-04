"""Track 3 verification package."""

from .hold import (
    HoldDecision,
    canonical_plan_signature,
    count_identical_plans,
    escalate_on_loop_limit,
    evaluate_hold,
)
from .stage import STAGE, VerifyStage
from .verification import VerifyOutcome, evaluate_verification

__all__ = [
    "HoldDecision",
    "STAGE",
    "VerifyOutcome",
    "VerifyStage",
    "canonical_plan_signature",
    "count_identical_plans",
    "escalate_on_loop_limit",
    "evaluate_hold",
    "evaluate_verification",
]

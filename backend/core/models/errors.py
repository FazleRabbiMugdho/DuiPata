"""Error body (§12) and DomainError hierarchy. Each error carries its code, HTTP status and detail."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .base import DModel


class ErrorBody(DModel):
    error: str
    message: str
    detail: dict[str, Any] = Field(default_factory=dict)


class DomainError(Exception):
    code = "DOMAIN_ERROR"
    status = 400

    def __init__(self, message: str | None = None, **detail: Any) -> None:
        self.message = message or self.code.replace("_", " ").capitalize()
        self.detail = detail
        super().__init__(self.message)

    def body(self) -> ErrorBody:
        return ErrorBody(error=self.code, message=self.message, detail=self.detail)


class ValidationFailed(DomainError):
    code, status = "VALIDATION_FAILED", 422


class NotFound(DomainError):
    code, status = "NOT_FOUND", 404


class IdempotencyKeyReused(DomainError):
    code, status = "IDEMPOTENCY_KEY_REUSED", 422


class Forbidden(DomainError):
    code, status = "FORBIDDEN", 403


class ApprovalRequired(DomainError):
    code, status = "APPROVAL_REQUIRED", 409


class RecentHumanChange(DomainError):
    code, status = "RECENT_HUMAN_CHANGE", 409


class ControllerConflict(DomainError):
    code, status = "CONTROLLER_CONFLICT", 409


class KillSwitchActive(DomainError):
    code, status = "KILL_SWITCH_ACTIVE", 409


class InvalidTransition(DomainError):
    code, status = "INVALID_TRANSITION", 409

    def __init__(self, current_status: str, attempted: str, message: str | None = None) -> None:
        super().__init__(
            message or f"cannot {attempted} while {current_status}",
            current_status=current_status,
            attempted=attempted,
        )
        self.current_status = current_status
        self.attempted = attempted


class VerificationRequired(DomainError):
    code, status = "VERIFICATION_REQUIRED", 409


class ReadOnlyMode(DomainError):
    code, status = "READ_ONLY_MODE", 503


class AiUnavailable(DomainError):
    code, status = "AI_UNAVAILABLE", 503

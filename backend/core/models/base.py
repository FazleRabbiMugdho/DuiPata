"""Shared Pydantic base for every contract model."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict


class DModel(BaseModel):
    """Strict by default: unknown fields are errors, so contracts cannot drift silently."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, use_enum_values=False)


class LooseModel(BaseModel):
    """For telemetry rows where every source column is preserved."""

    model_config = ConfigDict(extra="allow")


def utcnow() -> datetime:
    return datetime.now(UTC)


UtcDatetime = AwareDatetime

"""Part II Observe (72 h counters, R8). Filled in by Track 1 Prompt 3."""

from __future__ import annotations

from core.pipeline import ChainEnded, PipelineContext, StageResult


def observe_advanced(ctx: PipelineContext) -> StageResult | ChainEnded:
    return ChainEnded("observe", "Part II evaluator not enabled yet")

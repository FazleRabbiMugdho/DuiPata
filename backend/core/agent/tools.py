"""The 10 allowlisted typed tools (R15). Write tools never execute directly; they route through IncidentCommand."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from core.models.attribution import NeedsReview
from core.ports.types import FixtureQuery


@dataclass
class ToolContext:
    run_id: str
    incident_id: str | None
    ports: Any
    config: Any
    incident_command: Any | None = None
    known_evidence_ids: set[str] | None = None


class ToolRegistry:
    def __init__(self, handlers: dict[str, Callable[[dict[str, Any], ToolContext], dict[str, Any]]]) -> None:
        self._handlers = handlers

    def has(self, name: str) -> bool:
        return name in self._handlers

    def execute(self, name: str, args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        fn = self._handlers.get(name)
        if fn is None:
            raise KeyError(f"unknown tool '{name}'")
        return fn(args, ctx)


def _parse_dt(val: str) -> datetime:
    s = val.strip()
    return datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith("Z") else s)


def _tool_query_metrics(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.ports.metrics is None:
        return {"series": [], "note": "metrics port unavailable"}
    res = ctx.ports.metrics.query(
        FixtureQuery(
            kind="metric",
            filters={"promql": args["promql"], "run_id": ctx.run_id},
            start=_parse_dt(args["start"]),
            end=_parse_dt(args["end"]),
        ),
        _parse_dt(args["start"]),
        _parse_dt(args["end"]),
        int(args.get("step_s", 60)),
    )
    return {"count": len(res.series), "ids": [s.id for s in res.series]}


def _tool_query_logs(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.ports.logs is None:
        return {"lines": [], "note": "logs port unavailable"}
    res = ctx.ports.logs.query(
        FixtureQuery(
            kind="log",
            filters={"logql": args["logql"], "run_id": ctx.run_id, "limit": args.get("limit", 50)},
            start=_parse_dt(args["start"]),
            end=_parse_dt(args["end"]),
        ),
        _parse_dt(args["start"]),
        _parse_dt(args["end"]),
        int(args.get("limit", 50)),
    )
    return {"count": len(res.lines), "ids": [ln.id for ln in res.lines]}


def _tool_get_trace(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.ports.traces is None:
        return {"spans": [], "note": "traces port unavailable"}
    res = ctx.ports.traces.get_trace(args["trace_id"])
    return {"count": len(res.spans), "ids": [s.id for s in res.spans], "partial": res.partial}


def _tool_list_changes(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.ports.changes is None:
        return {"changes": [], "note": "changes port unavailable"}
    changes = ctx.ports.changes.list_changes(
        _parse_dt(args["start"]),
        _parse_dt(args["end"]),
        sources=args.get("sources"),
        object=args.get("object"),
        run_id=ctx.run_id,
    )
    return {"count": len(changes), "ids": [c.id for c in changes]}


def _tool_get_revision(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    if ctx.ports.changes is None:
        return {"revision": None}
    rev = ctx.ports.changes.get_revision(args["change_id"], run_id=ctx.run_id)
    return {"revision": rev.model_dump(mode="json") if rev else None}


def _tool_propose_attribution(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    return {"proposal": args, "status": "proposed"}


def _tool_propose_plan(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    return {"proposal": args, "status": "proposed"}


def _tool_ask_operator(args: dict[str, Any], _ctx: ToolContext) -> dict[str, Any]:
    nr = NeedsReview(
        question=str(args["question"]),
        missing=[str(o) for o in (args.get("options") or [])],
    )
    return {"needs_review": nr.model_dump(mode="json"), "status": "review_requested"}


def _tool_open_revert_pr(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Never executes directly; routes through IncidentCommand.create_plan when wired."""
    if ctx.incident_command is not None and ctx.incident_id is not None:
        return ctx.incident_command.create_plan(
            ctx.incident_id,
            actions=["open_revert_pr"],
            target=args["target"],
            field=args["field"],
            to_value=args["to_value"],
            evidence=args["evidence"],
            idempotency_key=args["idempotency_key"],
            dry_run=args["dry_run"],
            actor="auto-agent",
            role="agent",
        )
    return {"routed_to": "IncidentCommand.create_plan", "args": args, "status": "delegated_to_safety_chain"}


def _tool_apply_simulated_action(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    """Never executes directly; routes through IncidentCommand.create_plan / execute_action."""
    if ctx.incident_command is not None and ctx.incident_id is not None:
        return ctx.incident_command.create_plan(
            ctx.incident_id,
            actions=[args["action"]],
            target=args["target"],
            args=args.get("args") or {},
            idempotency_key=args["idempotency_key"],
            dry_run=args["dry_run"],
            actor="auto-agent",
            role="agent",
        )
    return {
        "routed_to": "IncidentCommand.execute_action",
        "args": args,
        "status": "delegated_to_safety_chain",
    }


def build_default_tools() -> ToolRegistry:
    return ToolRegistry(
        {
            "query_metrics": _tool_query_metrics,
            "query_logs": _tool_query_logs,
            "get_trace": _tool_get_trace,
            "list_changes": _tool_list_changes,
            "get_revision": _tool_get_revision,
            "propose_attribution": _tool_propose_attribution,
            "propose_plan": _tool_propose_plan,
            "ask_operator": _tool_ask_operator,
            "open_revert_pr": _tool_open_revert_pr,
            "apply_simulated_action": _tool_apply_simulated_action,
        }
    )

"""Bounded ReAct agent (R15, R16): typed tools, trajectories, role prompts, kill-switch & takeover safe."""

from .loop import AgentRunResult, AgentRuntime, run_agent_loop
from .roles import ROLE_SEQUENCE, build_role_prompt
from .tools import ToolRegistry, build_default_tools
from .trajectory import build_step_record, digest_json, step_to_event

__all__ = [
    "AgentRunResult",
    "AgentRuntime",
    "ROLE_SEQUENCE",
    "ToolRegistry",
    "build_default_tools",
    "build_role_prompt",
    "build_step_record",
    "digest_json",
    "run_agent_loop",
    "step_to_event",
]

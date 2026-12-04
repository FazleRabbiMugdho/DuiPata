from __future__ import annotations

import pytest

from core import projections
from core.config import adapter_options, load_config, parse_text
from core.events import ALL_EVENT_TYPES, make_event, parse_event
from core.lifecycle import State, TransitionContext, transition
from core.pipeline import ChainEnded, PipelineContext, PipelineRunner, StageResult, StubStage


def test_all_52_event_types_round_trip() -> None:
    assert len(ALL_EVENT_TYPES) == 52 == len(set(ALL_EVENT_TYPES))
    for t in ALL_EVENT_TYPES:
        ev = make_event(t, "platform", {"x": 1})
        assert parse_event(ev.model_dump(mode="json")).type == t
        assert {"run_id", "note", "config_snapshot_id"} <= set(ev.payload)


def test_unknown_event_type_fails_loudly() -> None:
    with pytest.raises(KeyError):
        make_event("incident_detectd", "platform")


def test_config_loads_and_hashes_deterministically(config) -> None:
    again = load_config(__import__("pathlib").Path(__file__).resolve().parents[4] / "config")
    assert config.snapshot_id == again.snapshot_id and config.snapshot_id.startswith("CFG-SNAP-")
    assert [t.action for t in config.slo.burn_rate_ladder] == ["page", "page", "ticket", "ticket"]
    assert config.safety_chain.chain == [
        "human_recency",
        "emergency",
        "self_heal_ownership",
        "sync_window",
        "idempotency",
        "blast_radius",
        "autonomy_level",
        "approval",
    ]
    assert len(config.snapshot_events()) == 6


def test_bad_config_value_is_rejected() -> None:
    with pytest.raises(Exception):  # noqa: B017
        parse_text("adapters", "metrics: mongo")


def test_adapter_options_come_from_config_types() -> None:
    assert adapter_options()["reasoning"] == ["llm", "rules", "fault"]


def test_projection_separates_processing_and_decision_rails() -> None:
    det = make_event(
        "incident_detected", "incident:INC-ABCDEF", {"incident_id": "INC-ABCDEF", "run_id": "RUN-ABCDEFGH"}
    )
    state, evs = State.DETECTED, [det]
    for cmd in ("start_attribution", "attribute", "plan", "needs_approval"):
        state, e = transition(state, cmd, TransitionContext("INC-ABCDEF", "RUN-ABCDEFGH"))
        evs += e
    row = projections.apply(evs)["incidents"]["INC-ABCDEF"]
    assert (row["status"], row["pipeline_status"], row["decision_status"]) == (
        "AWAITING_APPROVAL",
        "planned",
        "awaiting_approval",
    )


class _Detect:
    name = "observe"

    def run(self, ctx):
        det = make_event(
            "incident_detected", "incident:INC-ABCDEF", {"incident_id": "INC-ABCDEF", "run_id": ctx.run_id}
        )
        return StageResult(events=[det], scratch={"incident_id": "INC-ABCDEF", "state": "DETECTED"})


class _Attribute:
    name = "attribute"

    def run(self, ctx):
        from core.pipeline import LifecycleCommand

        return StageResult(commands=[LifecycleCommand("start_attribution"), LifecycleCommand("attribute")])


def test_runner_persists_each_stage_in_one_transaction(config, ports, store) -> None:
    runner = PipelineRunner(
        {"observe": _Detect(), "attribute": _Attribute(), "correlate": StubStage("correlate")}
    )
    ended = runner.run(PipelineContext("RUN-ABCDEFGH", ports, config))
    assert (
        isinstance(ended, ChainEnded) and ended.stage == "correlate"
    )  # key order: observe, correlate, attribute
    types = [e.type for e in store.read("incident:INC-ABCDEF")]
    assert types == ["incident_detected", "stage_completed", "chain_ended"]


def test_runner_with_unbuilt_stages_ends_cleanly_at_the_first_stage(config, ports, store) -> None:
    from core.pipeline import STAGE_ORDER

    runner = PipelineRunner({k: StubStage(k) for k in STAGE_ORDER})
    ended = runner.run(PipelineContext("RUN-ABCDEFGH", ports, config))
    assert ended == ChainEnded("collect", "stage not built yet")
    assert [e.type for e in store.read("run:RUN-ABCDEFGH")] == ["chain_ended"]


def test_runner_notifies_observers(config, ports) -> None:
    seen: list[str] = []
    r = PipelineRunner({"collect": StubStage("collect")})
    r.on_stage_start.append(lambda n, c: seen.append(f"start:{n}"))
    r.on_stage_end.append(lambda n, c: seen.append(f"end:{n}"))
    r.run(PipelineContext("RUN-ABCDEFGH", ports, config))
    assert seen == ["start:collect", "end:collect"]


def test_config_dir_resolves_from_the_backend_folder(monkeypatch) -> None:
    """`uv --directory backend run ...` starts in backend/, where a relative 'config' does not exist."""
    import os

    import wiring

    monkeypatch.chdir(wiring.__file__.rsplit("wiring.py", 1)[0])
    monkeypatch.delenv("DUIPATA_CONFIG_DIR", raising=False)
    assert (wiring.config_dir() / "slo.yaml").exists() and os.getcwd().endswith("backend")

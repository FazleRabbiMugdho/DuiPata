"""Unit tests for Blast Radius, Retry Amplification, Severity, LLM Adapters, Circuit Breaker, and Narrative (Prompt 2)."""

from __future__ import annotations

import json

import httpx
import pytest

from adapters.fixtures.loader import load_bundle
from adapters.reasoning import REGISTRY as REASONING_REGISTRY
from adapters.reasoning.llm_fallback import FallbackReasoningAdapter
from adapters.reasoning.llm_groq import GroqReasoningAdapter
from adapters.reasoning.llm_ollama import OllamaReasoningAdapter
from adapters.reasoning.llm_openrouter import OpenRouterReasoningAdapter
from adapters.resilience import CircuitBreaker, guard
from core.attribute.narrative import generate_narrative, post_check_narrative
from core.attribute.stage import AttributeStage
from core.config import ConfigBundle
from core.decide.amplification import compute_amplification
from core.decide.blast import compute_blast_radius
from core.decide.severity import evaluate_severity
from core.events import make_event
from core.models.attribution import Attribution, FieldChange
from core.models.errors import AiUnavailable
from core.models.evidence import EvidenceSet
from core.models.ids import new_incident_id
from core.models.slo import BudgetStatus, SliResult, TierDecision
from core.pipeline import PipelineContext, PipelineRunner, Ports, StageResult


def _sli(err_rate: float, burn: float, tier_action: str | None = "page", shed: float = 0.0) -> SliResult:
    tiers = []
    if tier_action:
        tiers.append(
            TierDecision(
                tier=1 if tier_action == "page" else 3,
                long="1h",
                short="5m",
                factor=14.4 if tier_action == "page" else 3.0,
                long_burn=burn,
                short_burn=burn,
                fired=True,
                action=tier_action,
            )
        )
    return SliResult(
        service="payments-api",
        good=int(30000 * (1 - err_rate)),
        total=30000,
        sli=1 - err_rate,
        error_rate=err_rate,
        single_window_burn=burn,
        tiers=tiers,
        shed_rate=shed,
        budget=BudgetStatus(total=259200, consumed=1200, remaining=258000, consumed_pct=0.46),
        config_snapshot_id="CFG-SNAP-test",
    )


def test_scenario_d_amplification_both_readings() -> None:
    b = load_bundle("D", reading="corrected")
    ev = EvidenceSet(metrics=list(b.metric_series), logs=list(b.log_lines), spans=list(b.trace_spans))
    sli = _sli(0.04, 40.0)
    amp = compute_amplification(evidence=ev, requests=b.requests, sli=sli)
    assert amp.upstream_rq_total == 32400
    assert amp.upstream_rq_retry == 2400
    assert amp.part1_internal_error_rate == 0.12
    assert amp.part1_amplification_factor == 3.0
    assert amp.corrected_failed_attempt_rate == 0.1111
    assert amp.corrected_attempts_per_failed_request == 3.0
    assert amp.corrected_load_amplification == 1.08
    assert amp.budget_charged_on == "user_visible_error_rate"


def test_blast_radius_stays_on_edge_path(config: ConfigBundle) -> None:
    b = load_bundle("A", reading="corrected")
    ev = EvidenceSet(metrics=list(b.metric_series), logs=list(b.log_lines), spans=list(b.trace_spans))
    attr = Attribution(
        object_kind="DestinationRule",
        object_name="ledger-service",
        fields=[FieldChange(field="tcp.maxConnections", previous_value="200", current_value="20")],
        mechanism="pending_queue_overflow",
        support_text="4 of 5",
    )
    blast = compute_blast_radius(
        sli=_sli(0.142, 142.0),
        attribution=attr,
        evidence=ev,
        requests=b.requests,
        context=b.context.model_dump(),
        cfg=config,
    )
    assert "payments-api" in blast.services
    assert "ledger-service" in blast.services
    for off in ("settlement-service", "notification-service", "fx-rates-cache"):
        assert off not in blast.services


def test_severity_strategy_and_loud_internal_batch_stays_sev3() -> None:
    assert (
        evaluate_severity(
            sli=_sli(0.142, 142.0, "page"), attribution=None, needs_review=None, blast=None
        ).level
        == "SEV-1"
    )
    assert (
        evaluate_severity(
            sli=_sli(0.0004, 0.4, None),
            attribution=Attribution(
                object_kind="Pod", object_name="payments-api-x", mechanism="pod_crash", support_text="3/3"
            ),
            needs_review=None,
            blast=None,
        ).level
        == "SEV-2"
    )
    assert (
        evaluate_severity(
            sli=_sli(0.005, 5.0, "ticket", shed=0.3), attribution=None, needs_review=None, blast=None
        ).level
        == "SEV-3"
    )
    # 300 loud internal batch errors off-path must remain SEV-3
    assert (
        evaluate_severity(
            sli=None, attribution=None, needs_review=None, blast=None, is_off_path_only=True
        ).level
        == "SEV-3"
    )


def test_ollama_and_groq_adapters_with_mock_transport(config: ConfigBundle, monkeypatch) -> None:
    sample_resp = {
        "model": "qwen3:8b",
        "prompt_eval_count": 120,
        "eval_count": 45,
        "message": {
            "content": json.dumps(
                {
                    "hypotheses": [],
                    "log_classifications": [],
                    "injection_suspected": [],
                    "needs_review_question": None,
                }
            )
        },
    }
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=sample_resp))
    ollama = OllamaReasoningAdapter(config, transport=transport)
    out = ollama.propose_attribution({"system_prompt": "test", "metrics": []})
    assert json.loads(out.text)["hypotheses"] == []
    assert out.tokens_in == 120

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    groq = GroqReasoningAdapter(config)
    with pytest.raises(AiUnavailable):
        groq.propose_attribution({"system_prompt": "test"})

    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    g_resp = {
        "model": "llama-3.3-70b-versatile",
        "choices": [{"message": {"content": out.text}}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 20},
    }
    groq_ok = GroqReasoningAdapter(
        config, transport=httpx.MockTransport(lambda req: httpx.Response(200, json=g_resp))
    )
    assert groq_ok.propose_attribution({"system_prompt": "test"}).tokens_in == 50


def test_circuit_breaker_opens_and_falls_back_to_rules(config: ConfigBundle, store, clock) -> None:
    b = load_bundle("A", reading="corrected")
    ev = EvidenceSet(
        metrics=list(b.metric_series),
        logs=list(b.log_lines),
        spans=list(b.trace_spans),
        changes=list(b.change_events),
    )

    class _TimeoutReasoning:
        def __init__(self):
            self.calls = 0

        def propose_attribution(self, payload):
            self.calls += 1
            raise TimeoutError("ollama timed out")

        def propose_plan(self, payload):
            raise TimeoutError("ollama timed out")

        def narrate(self, facts):
            raise TimeoutError("ollama timed out")

    failing = _TimeoutReasoning()
    guarded_reasoning = guard("reasoning", failing, failures=2, window_s=60, open_s=120)
    ports = Ports(audit_store=store, clock=clock, reasoning=guarded_reasoning)
    clock.set(b.clock_time())

    # Trigger 2 runs so breaker opens (2 failures in 60s), then 3rd call hits CircuitOpen immediately
    for idx in range(2):
        iid = new_incident_id()
        rid = f"RUN-CB00000{idx}"
        store.append(
            f"incident:{iid}",
            [make_event("incident_detected", f"incident:{iid}", {"incident_id": iid, "run_id": rid})],
            expected_seq=0,
        )

        class _Obs:
            name = "observe"

            def __init__(self, incident_id: str = iid) -> None:
                self._iid = incident_id

            def run(self, ctx):
                return StageResult(
                    scratch={
                        "incident_id": self._iid,
                        "state": "DETECTED",
                        "evidence_set": ev,
                        "sli_result": _sli(0.142, 142.0),
                        "context": b.context.model_dump(),
                        "window_start": b.window.start,
                        "window_end": b.window.end,
                        "reading": "corrected",
                    }
                )

        PipelineRunner({"observe": _Obs(), "attribute": AttributeStage()}).run(
            PipelineContext(rid, ports, config)
        )

    assert guarded_reasoning.breaker.state == "open"
    ai_unavail_evs = store.read_type("ai_unavailable")
    assert len(ai_unavail_evs) >= 2
    assert ai_unavail_evs[0].payload["fallback"] == "rules"
    assert "preserved_input" in ai_unavail_evs[0].payload
    # Rules fallback still produced a SUPPORTED attribution!
    assert len(store.read_type("cause_attributed")) == 2


def test_narrative_post_check_strips_invented_ids_and_confidence_pct() -> None:
    raw = [
        "Burning: payments-api error rate 14.20% (142x burn). [MET-A4]",
        "Broken: DestinationRule/ledger-service is 97% likely the cause. [SPN-Z99]",
        "Will do: Open revert PR. [CFG-014b]",
        "Will not do: Auto-revert human change. [CFG-014b]",
    ]
    kept, stripped = post_check_narrative(raw, {"MET-A4", "CFG-014b"}, ["pod health unavailable"])
    assert len(stripped) == 1
    assert "SPN-Z99" in stripped[0]
    assert not any("97%" in ln or "SPN-Z99" in ln for ln in kept)
    assert any(ln.startswith("Unknown:") for ln in kept)

    # Also test full generate_narrative fallback when LLM injects bad lines
    b = load_bundle("A", reading="corrected")
    ev = EvidenceSet(metrics=list(b.metric_series), logs=list(b.log_lines), spans=list(b.trace_spans))

    class _BadNarrator:
        def narrate(self, facts):
            from core.ports.types import RawModelOutput

            return RawModelOutput(text="We are 97% confident. [SPN-FAKE]", model="bad")

    res = generate_narrative(
        reasoning_port=_BadNarrator(),
        sli_summary={"service": "payments-api", "error_rate": 0.142, "single_window_burn": 142.0},
        attribution=None,
        needs_review=None,
        evidence=ev,
        known_evidence_ids={"MET-A4"},
    )
    assert res.source == "rules"
    assert not any("97%" in ln or "SPN-FAKE" in ln for ln in res.lines)


def test_fallback_adapter_uses_primary_when_healthy(config: ConfigBundle, monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    g_resp = {
        "model": "llama-3.3-70b-versatile",
        "choices": [{"message": {"content": '{"hypotheses": []}'}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 10},
    }
    groq_calls = 0
    ollama_calls = 0

    def _groq_handler(req):
        nonlocal groq_calls
        groq_calls += 1
        return httpx.Response(200, json=g_resp)

    def _ollama_handler(req):
        nonlocal ollama_calls
        ollama_calls += 1
        return httpx.Response(500)

    fb = FallbackReasoningAdapter(
        GroqReasoningAdapter(config, transport=httpx.MockTransport(_groq_handler)),
        OllamaReasoningAdapter(config, transport=httpx.MockTransport(_ollama_handler)),
        primary_breaker=CircuitBreaker("reasoning:groq", failures=2, window_s=60, open_s=120),
    )
    out = fb.propose_attribution({"system_prompt": "test"})
    assert out.model == "llama-3.3-70b-versatile"
    assert groq_calls == 1
    assert ollama_calls == 0
    assert fb.status()["active_provider"] == "groq"
    assert fb.status()["active_model"] == config.agent.reasoning.groq["model"]
    assert fb.status()["primary_breaker"] == "closed"


def test_fallback_adapter_falls_back_to_ollama_and_trips_primary_breaker(
    config: ConfigBundle, monkeypatch
) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    o_resp = {
        "model": "qwen3:8b",
        "prompt_eval_count": 40,
        "eval_count": 15,
        "message": {"content": '{"hypotheses": []}'},
    }
    ollama_calls = 0

    def _ollama_handler(req):
        nonlocal ollama_calls
        ollama_calls += 1
        return httpx.Response(200, json=o_resp)

    class _CountingGroq(GroqReasoningAdapter):
        def __init__(self, cfg: ConfigBundle) -> None:
            super().__init__(cfg)
            self.attempts = 0

        def propose_attribution(self, payload):
            self.attempts += 1
            return super().propose_attribution(payload)

    groq = _CountingGroq(config)
    breaker = CircuitBreaker("reasoning:groq", failures=2, window_s=60, open_s=120)
    fb = FallbackReasoningAdapter(
        groq,
        OllamaReasoningAdapter(config, transport=httpx.MockTransport(_ollama_handler)),
        primary_breaker=breaker,
    )

    for _ in range(3):
        out = fb.propose_attribution({"system_prompt": "test"})
        assert out.model == "qwen3:8b"

    assert breaker.state == "open"
    assert groq.attempts == 2  # 3rd call skipped Groq once breaker opened
    assert ollama_calls == 3
    st = fb.status()
    assert st["active_provider"] == "ollama"
    assert st["active_model"] == "qwen3:8b"
    assert st["primary_breaker"] == "open"


def test_fallback_adapter_raises_when_both_fail(config: ConfigBundle, monkeypatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    fb = FallbackReasoningAdapter(
        GroqReasoningAdapter(config),
        OllamaReasoningAdapter(config, transport=httpx.MockTransport(lambda req: httpx.Response(503))),
    )
    with pytest.raises(AiUnavailable):
        fb.propose_plan({"system_prompt": "test"})


def test_registry_builds_fallback_adapter_from_config(config: ConfigBundle) -> None:
    adapter = REASONING_REGISTRY["llm"](config)
    assert isinstance(adapter, FallbackReasoningAdapter)
    assert isinstance(adapter.primary, GroqReasoningAdapter)
    assert isinstance(adapter.fallback, OllamaReasoningAdapter)
    assert isinstance(adapter.tertiary, OpenRouterReasoningAdapter)
    assert adapter.primary_breaker is not None


def test_openrouter_adapter_sends_max_tokens_and_headers(config: ConfigBundle, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-test-key")
    seen: dict[str, object] = {}

    def _handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("Authorization")
        seen["title"] = req.headers.get("X-Title")
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-4o-mini",
                "choices": [{"message": {"content": '{"hypotheses": []}'}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 11},
            },
        )

    adapter = OpenRouterReasoningAdapter(config, transport=httpx.MockTransport(_handler))
    out = adapter.propose_attribution({"system_prompt": "test"})
    assert out.model == "openai/gpt-4o-mini"
    assert out.tokens_in == 42
    assert seen["url"] == "https://openrouter.ai/api/v1/chat/completions"
    assert seen["auth"] == "Bearer or-test-key"
    assert seen["title"] == "DuiPata"
    assert seen["body"]["max_tokens"] == 2048  # type: ignore[index]


def test_three_tier_fallback_groq_to_ollama_to_openrouter(config: ConfigBundle, monkeypatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "g-key")
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-key")
    or_calls = 0

    def _or_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal or_calls
        or_calls += 1
        return httpx.Response(
            200,
            json={
                "model": "openai/gpt-4o-mini",
                "choices": [{"message": {"content": '{"hypotheses": []}'}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 5},
            },
        )

    fb = FallbackReasoningAdapter(
        GroqReasoningAdapter(config, transport=httpx.MockTransport(lambda _r: httpx.Response(400))),
        OllamaReasoningAdapter(config, transport=httpx.MockTransport(lambda _r: httpx.Response(503))),
        tertiary=OpenRouterReasoningAdapter(config, transport=httpx.MockTransport(_or_handler)),
        primary_breaker=CircuitBreaker("reasoning:groq", failures=2, window_s=60, open_s=120),
        fallback_breaker=CircuitBreaker("reasoning:ollama", failures=2, window_s=60, open_s=120),
        tertiary_breaker=CircuitBreaker("reasoning:openrouter", failures=2, window_s=60, open_s=120),
        primary_provider="groq",
        fallback_provider="ollama",
        tertiary_provider="openrouter",
    )
    out = fb.propose_attribution({"system_prompt": "test"})
    assert out.model == "openai/gpt-4o-mini"
    assert or_calls == 1
    st = fb.status()
    assert st["active_provider"] == "openrouter"
    assert st["active_model"] == "openai/gpt-4o-mini"
    assert st["tertiary_provider"] == "openrouter"

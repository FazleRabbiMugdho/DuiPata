from __future__ import annotations

import json

import pytest

from adapters.fixtures.loader import FixtureNotFound, list_available, load_bundle

PART1 = list("ABCDEFGH")
ADVANCED = list("IJKLMNOPQ")


@pytest.mark.parametrize("sid", PART1)
@pytest.mark.parametrize("reading", ["corrected", "part1"])
def test_request_counts_equal_the_index(sid, reading, index) -> None:
    want = next(s for s in index["scenarios"] if s["id"] == sid)["counts"]["request_observations"]
    b = load_bundle(sid, reading=reading)
    assert len(b.requests) == want and b.reading == reading and b.kind == "part1"


def test_scenario_d_has_32400_rows() -> None:
    assert len(load_bundle("D").requests) == 32_400


def test_derived_request_ids_and_aware_utc_timestamps() -> None:
    b = load_bundle("A")
    assert b.requests[0].id == "REQ-00001" and b.requests[-1].id == "REQ-30000"
    assert b.requests[0].timestamp.utcoffset().total_seconds() == 0
    assert b.requests[0].raw_ts == "+0s"
    assert b.requests[0].timestamp == b.window.start


def test_corrected_b_has_4242_failed_canary_rows() -> None:
    b = load_bundle("B", reading="corrected")
    assert sum(r.is_canary and r.outcome == "error" for r in b.requests) == 4_242
    assert sum(r.outcome == "error" for r in b.requests) == 4_260
    assert sum((not r.is_canary) and r.outcome == "error" for r in b.requests) == 18


def test_corrected_a_has_the_pending_requests_field_and_merge_times() -> None:
    b = load_bundle("A", reading="corrected")
    fields = {c.field for c in b.change_events}
    assert "trafficPolicy.connectionPool.http.http1MaxPendingRequests" in fields
    assert b.corrections


def test_g_commit_carries_commit_merge_and_sync_times() -> None:
    c = next(c for c in load_bundle("G").change_events if c.merged_at)
    assert c.committed_at < c.merged_at <= c.synced_at and c.last_touch() == c.synced_at


def test_context_keys_missing_from_the_file_are_none_not_invented() -> None:
    a = load_bundle("A").context
    assert a.sync_windows is None and a.mesh_mode is None and a.controllers is None
    assert load_bundle("G").context.controllers[0]["self_heal"] is True
    assert load_bundle("F").context.decision_time is not None
    assert load_bundle("F").clock_time() == load_bundle("F").context.decision_time
    assert load_bundle("A").clock_time() == load_bundle("A").window.end


@pytest.mark.parametrize("sid", ADVANCED)
def test_every_advanced_file_has_4320_point_counters_with_a_scrape_gap(sid) -> None:
    b = load_bundle(sid)
    assert b.kind == "advanced" and b.counters
    assert all(len(c.points) == 4_320 for c in b.counters)
    assert any(p.value is None for c in b.counters for p in c.points)  # gap preserved, never zero


def test_scrape_gap_is_none_not_zero() -> None:
    gaps = [(c, i) for c in load_bundle("I").counters for i, p in enumerate(c.points) if p.value is None]
    assert gaps and all(c.points[i].value is None for c, i in gaps)


def test_scenario_i_has_a_client_span_without_a_server_child() -> None:
    b = load_bundle("I")
    with_server_child = {s.parent_span_id for s in b.trace_spans if s.kind == "SERVER"}
    orphans = [s for s in b.trace_spans if s.kind == "CLIENT" and s.span_id not in with_server_child]
    assert orphans


def test_scenario_a_trace_has_a_client_span_with_no_ledger_server_span() -> None:
    spans = [s for s in load_bundle("A").trace_spans if s.trace_id == "tr-a01"]
    assert any(s.kind == "CLIENT" and s.service == "payments-api" for s in spans)
    assert not any(s.kind == "SERVER" and s.service == "ledger-service" for s in spans)


def test_fx_rates_service_and_fx_rates_cache_stay_distinct() -> None:
    b = load_bundle("A")
    ids = {s.id for s in b.context.services}
    assert {"fx-rates-service", "fx-rates-cache"} <= ids
    assert next(s for s in b.context.services if s.id == "fx-rates-service").edge_path
    assert not next(s for s in b.context.services if s.id == "fx-rates-cache").edge_path


def test_every_variant_in_the_index_loads(adv_index) -> None:
    assert len(adv_index["variants"]) == 10
    for v in adv_index["variants"]:
        b = load_bundle(v["id"])
        assert (
            b.kind == "variant"
            and b.scenario
            and b.counters
            and len(b.counters) == v["counts"]["counter_series"]
        )
        assert load_bundle("I", variant=v["id"]).scenario == b.scenario


def test_stats_missing_variant_really_lacks_the_overflow_series(adv_index) -> None:
    names = {c.name for c in load_bundle("stats-missing").counters}
    assert "envoy_cluster_upstream_rq_pending_overflow" not in names
    assert "envoy_cluster_upstream_rq_pending_overflow" in {
        c.name for c in load_bundle("latency-queueing").counters
    }


def test_llm_faults_yield_f1_to_f5_with_an_expected_guardrail() -> None:
    b = load_bundle("R")
    outs = b.llm_faults["outputs"]
    ids = [o["id"] for o in outs]
    assert (
        ids[:4] == ["LLM-F1", "LLM-F2", "LLM-F3", "LLM-F4"] and sum(i.startswith("LLM-F5.") for i in ids) == 5
    )
    assert all(o["expected_guardrail"] in {"input", "tool", "output", "policy", "budget"} for o in outs)
    assert b.kind == "agentic" and len(b.requests) == 30_000  # paired with the corrected A incident context


def test_change_events_from_all_four_sources_are_normalised() -> None:
    b = load_bundle("I")
    assert {c.source for c in b.change_events} == {"git", "gitops", "k8s_audit", "feature_flag"}
    git = next(c for c in b.change_events if c.source == "git")
    assert git.commit_sha == git.id and git.author and git.committed_at.tzinfo is not None
    k8s = next(c for c in b.change_events if c.source == "k8s_audit")
    assert k8s.author and k8s.object_name


def test_resolution_goes_through_the_index_not_file_names(reseeded) -> None:
    idx = reseeded / "index.json"
    d = json.loads(idx.read_text(encoding="utf-8"))
    (reseeded / "scenario-A.compact.json").rename(reseeded / "zz-renamed.json")
    for s in d["scenarios"]:
        if s["id"] == "A":
            s["file"] = "zz-renamed.json"
    idx.write_text(json.dumps(d), encoding="utf-8")
    assert len(load_bundle("A", reading="part1", root=reseeded).requests) == 30_000


def test_loading_from_a_reseeded_copy_works_and_never_touches_the_source(reseeded, fx) -> None:
    before = (fx / "scenario-A.compact.json").stat().st_mtime_ns
    a, i = load_bundle("A", root=reseeded), load_bundle("I", root=reseeded)
    assert len(a.requests) == 30_000 and len(i.counters) == 20
    assert (fx / "scenario-A.compact.json").stat().st_mtime_ns == before
    assert str(reseeded) in a.source_file


def test_renamed_sha_and_author_still_load_with_no_id_assumptions(reseeded) -> None:
    p = reseeded / "corrected" / "scenario-G.compact.json"
    text = (
        p.read_text(encoding="utf-8").replace("a41f9c2", "deadbee").replace("farhana.akter", "someone.else")
    )
    p.write_text(text, encoding="utf-8")
    b = load_bundle("G", root=reseeded)
    assert {c.commit_sha for c in b.change_events} == {"deadbee"}
    assert all(c.author == "someone.else@kolapata.example" for c in b.change_events)


def test_cache_reuses_the_bundle_and_notices_a_changed_file(reseeded) -> None:
    a1 = load_bundle("B", root=reseeded)
    assert load_bundle("B", root=reseeded) is a1
    p = reseeded / "corrected" / "scenario-B.compact.json"
    p.write_text(
        p.read_text(encoding="utf-8").replace("Canary is failing", "Canary is failing today"),
        encoding="utf-8",
    )
    assert load_bundle("B", root=reseeded).title.endswith("today")


def test_unknown_scenario_lists_what_is_known() -> None:
    with pytest.raises(FixtureNotFound) as e:
        load_bundle("Z")
    assert "A" in str(e.value) and "http2" in str(e.value)


def test_available_scenarios_cover_a_to_r_and_ten_variants() -> None:
    av = list_available()
    assert [a["id"] for a in av if a["kind"] != "variant"] == list("ABCDEFGHIJKLMNOPQR")
    assert sum(a["kind"] == "variant" for a in av) == 10


def test_loader_does_not_mutate_source_files(fx) -> None:
    f = fx / "corrected" / "scenario-A.compact.json"
    before = f.read_bytes()
    load_bundle("A")
    assert f.read_bytes() == before

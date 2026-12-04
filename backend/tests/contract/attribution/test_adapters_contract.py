"""Contract tests for Track 2 ports: Reasoning (rules/fault/llm) and ChangeEventPort (fixture/git_local)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import git

from adapters.changes.fixture_changes import FixtureChangeAdapter
from adapters.changes.git_local import GitLocalChangeAdapter
from adapters.fixtures.loader import load_bundle
from adapters.reasoning.fault import FaultReasoningAdapter
from adapters.reasoning.rules import RulesReasoningAdapter
from core.config import ConfigBundle


def test_reasoning_adapters_implement_protocol_contract(config: ConfigBundle) -> None:
    rules = RulesReasoningAdapter(config)
    out = rules.propose_attribution({"logs": [], "metrics": [], "spans": [], "changes": []})
    assert out.text and out.model == "rules"
    plan = rules.propose_plan({"incident_id": "INC-AAAAAA"})
    assert "open_revert_pr" in plan.text

    fault = FaultReasoningAdapter(config)
    f1 = fault.propose_plan({})
    assert f1.model == "LLM-F1"


def test_change_event_adapters_fixture_and_git_local_agree(
    config: ConfigBundle, store, tmp_path: Path
) -> None:
    # 1. FixtureChangeAdapter over loaded Part II changes (all 4 sources)
    b = load_bundle("K")
    for ch in b.change_events:
        store.put_observations(
            "RUN-CTR001",
            [
                {
                    "id": ch.id,
                    "source": ch.source,
                    "kind": "change",
                    "entity": ch.object_name or "mesh",
                    "payload": ch.model_dump(mode="json"),
                }
            ],
        )
    fix_adapter = FixtureChangeAdapter(config, audit_store=store)
    found = fix_adapter.list_changes(
        b.window.start - timedelta(days=7),
        b.window.end + timedelta(days=1),
        sources=["git", "gitops", "k8s_audit", "feature_flag"],
        run_id="RUN-CTR001",
    )
    assert {c.source for c in found} == {"git", "gitops", "k8s_audit", "feature_flag"}
    assert fix_adapter.get_revision("FLAG-005", run_id="RUN-CTR001") is not None

    # 2. GitLocalChangeAdapter over a real temporary Git repo with YAML field diff
    repo_dir = tmp_path / "infra-mesh"
    repo_dir.mkdir()
    repo = git.Repo.init(repo_dir)
    dr_dir = repo_dir / "destinationrules"
    dr_dir.mkdir()
    dr_file = dr_dir / "ledger-service.yaml"
    dr_file.write_text(
        "kind: DestinationRule\nmetadata:\n  name: ledger-service\nspec:\n  trafficPolicy:\n    connectionPool:\n      tcp:\n        maxConnections: 200\n",
        encoding="utf-8",
    )
    with repo.config_writer() as cw:
        cw.set_value("user", "name", "Farhana Akter")
        cw.set_value("user", "email", "farhana.akter@kolapata.example")
    repo.index.add([str(dr_file.relative_to(repo_dir))])
    repo.index.commit("init ledger dr")

    dr_file.write_text(
        "kind: DestinationRule\nmetadata:\n  name: ledger-service\nspec:\n  trafficPolicy:\n    connectionPool:\n      tcp:\n        maxConnections: 20\n",
        encoding="utf-8",
    )
    repo.index.add([str(dr_file.relative_to(repo_dir))])
    c2 = repo.index.commit("hotfix: cap ledger pool (#101)")

    git_adapter = GitLocalChangeAdapter(config, repo_root=repo_dir)
    changes = git_adapter.list_changes(
        datetime.now(UTC) - timedelta(hours=1),
        datetime.now(UTC) + timedelta(hours=1),
    )
    diff_ev = next(c for c in changes if c.field == "trafficPolicy.connectionPool.tcp.maxConnections")
    assert diff_ev.previous_value == "200" and diff_ev.current_value == "20"
    assert diff_ev.object_kind == "DestinationRule" and diff_ev.object_name == "ledger-service"
    assert diff_ev.squash is True and diff_ev.signed is False
    assert git_adapter.get_revision(c2.hexsha[:7]) is not None

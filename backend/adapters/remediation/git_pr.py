"""Local bare Git repo + worktree PR Remediation adapter (R11, Scenario G, gitops-revert-conflict)."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import uuid
from pathlib import Path
from typing import Any

import yaml

from adapters.store.outbox_dispatch import pr_list, pr_upsert, sim_state_get, sim_state_set
from core.config import ConfigBundle
from core.models.plan import PlanAction
from core.ports.types import ActionOutcome

_GIT_AUTHOR_EMAIL = os.environ.get("DUIPATA_GIT_AUTHOR_EMAIL", "duipata-bot@duipata.local")
_GIT_ENV_EXTRA = {
    "GIT_AUTHOR_NAME": "DuiPata Remediation Bot",
    "GIT_AUTHOR_EMAIL": _GIT_AUTHOR_EMAIL,
    "GIT_COMMITTER_NAME": "DuiPata Remediation Bot",
    "GIT_COMMITTER_EMAIL": _GIT_AUTHOR_EMAIL,
    "GIT_TERMINAL_PROMPT": "0",
}


def _rmtree(path: Path) -> None:
    if not path.exists():
        return

    def _on_err(func: Any, p: str, _exc: Any) -> None:
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(path, onexc=_on_err)


def _tmp_wt(parent: Path, prefix: str) -> Path:
    return parent / f"{prefix}-{uuid.uuid4().hex[:8]}"


def _commit(wt: Path, message: str) -> None:
    status = _git(["status", "--porcelain"], cwd=wt).stdout.strip()
    cmd = ["commit", "-m", message] if status else ["commit", "--allow-empty", "-m", message]
    _git(cmd, cwd=wt)


def _git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **_GIT_ENV_EXTRA}
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=check,
    )


def _manifest_relpath(target: str, explicit_path: str | None = None) -> str:
    if explicit_path:
        return explicit_path.lstrip("/")
    if "/" in target and not target.startswith("/"):
        kind, name = target.split("/", 1)
        return f"{kind.lower()}s/{name}.yaml"
    return f"manifests/{target.strip('/').replace('/', '_') or 'service'}.yaml"


def _get_nested(doc: dict[str, Any], dotted: str) -> Any:
    cur: Any = doc
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_nested(doc: dict[str, Any], dotted: str, value: Any) -> Any:
    parts = dotted.split(".")
    cur = doc
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    old = cur.get(parts[-1])
    cur[parts[-1]] = value
    return old


def _coerce_value(val: Any) -> Any:
    if isinstance(val, (int, float, bool)) or val is None:
        return val
    s = str(val)
    if s.isdigit():
        return int(s)
    if s.lower() == "true":
        return True
    if s.lower() == "false":
        return False
    return val


class GitPrRemediation:
    """Simulated Git PR remediation backed by a real local bare Git repository under data/git-sim/<run_id>/infra-mesh.git."""

    name = "git_pr"

    def __init__(
        self,
        config: ConfigBundle,
        *,
        audit_store: Any = None,
        root_dir: Path | str | None = None,
        **_: Any,
    ) -> None:
        self.config = config
        self.store = audit_store
        default_root = Path(
            os.environ.get("DUIPATA_GIT_SIM_DIR")
            or (Path(__file__).resolve().parents[3] / "data" / "git-sim")
        )
        self.root_dir = Path(root_dir) if root_dir is not None else default_root
        self._mem_applied: dict[str, ActionOutcome] = {}

    def repo_dir(self, run_id: str = "default") -> Path:
        safe = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in (run_id or "default"))
        return self.root_dir / safe / "infra-mesh.git"

    def ensure_repo(
        self,
        *,
        run_id: str = "default",
        target: str = "DestinationRule/ledger-service",
        manifest_path: str | None = None,
        initial_fields: dict[str, Any] | None = None,
    ) -> Path:
        bare = self.repo_dir(run_id)
        if (bare / "HEAD").exists():
            return bare

        bare.parent.mkdir(parents=True, exist_ok=True)
        _git(["init", "--bare", "--initial-branch=main", str(bare)], cwd=bare.parent)
        _git(["symbolic-ref", "HEAD", "refs/heads/main"], cwd=bare, check=False)

        wt = _tmp_wt(bare.parent, "wt-init")
        _git(["clone", str(bare), str(wt)], cwd=bare.parent)
        _git(["checkout", "-B", "main"], cwd=wt)

        rel = _manifest_relpath(target, manifest_path)
        fpath = wt / rel
        fpath.parent.mkdir(parents=True, exist_ok=True)
        kind, _, name = target.partition("/")
        doc: dict[str, Any] = {
            "apiVersion": "networking.istio.io/v1beta1",
            "kind": kind or "DestinationRule",
            "metadata": {"name": name or "payments-api"},
            "spec": {"host": f"{name or 'payments-api'}.payments.svc.cluster.local"},
            "trafficPolicy": {
                "connectionPool": {
                    "tcp": {"maxConnections": 200},
                    "http": {"http1MaxPendingRequests": 1024},
                }
            },
        }
        for fk, fv in (initial_fields or {}).items():
            _set_nested(doc, fk, _coerce_value(fv))
        fpath.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")

        _git(["add", "."], cwd=wt)
        _commit(wt, "baseline: healthy mesh policy")
        _git(["push", "-u", "origin", "main"], cwd=wt)
        _rmtree(wt)
        return bare

    def commit_manifest_change(
        self,
        *,
        run_id: str,
        target: str,
        field: str,
        value: Any,
        message: str,
        manifest_path: str | None = None,
    ) -> str:
        """Apply a commit onto main (used in tests/scenarios to seed regression & emergency commits)."""
        bare = self.ensure_repo(run_id=run_id, target=target, manifest_path=manifest_path)
        wt = _tmp_wt(bare.parent, "wt-seed")
        _git(["clone", "--branch", "main", str(bare), str(wt)], cwd=bare.parent)
        rel = _manifest_relpath(target, manifest_path)
        fpath = wt / rel
        doc = yaml.safe_load(fpath.read_text(encoding="utf-8")) if fpath.exists() else {}
        if not isinstance(doc, dict):
            doc = {}
        _set_nested(doc, field, _coerce_value(value))
        fpath.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
        _git(["add", rel], cwd=wt)
        _commit(wt, message)
        sha = _git(["rev-parse", "--short=7", "HEAD"], cwd=wt).stdout.strip()
        _git(["push", "origin", "main"], cwd=wt)
        _rmtree(wt)
        return sha

    def read_manifest(
        self, target: str, *, run_id: str = "default", manifest_path: str | None = None
    ) -> dict[str, Any]:
        bare = self.ensure_repo(run_id=run_id, target=target, manifest_path=manifest_path)
        rel = _manifest_relpath(target, manifest_path)
        res = _git(["show", f"main:{rel}"], cwd=bare, check=False)
        if res.returncode != 0:
            return {}
        loaded = yaml.safe_load(res.stdout)
        return loaded if isinstance(loaded, dict) else {}

    def read_live(self, object: str, field: str) -> Any:
        # Check live simulated cluster first, then Git declared main manifest
        if self.store is not None:
            row = sim_state_get(self.store, object)
            if row:
                st = row.get("state") or {}
                if field in st:
                    return st[field]
                if field in (st.get("fields") or {}):
                    return st["fields"][field]
        doc = self.read_manifest(object)
        return _get_nested(doc, field)

    def open_pr(
        self,
        *,
        incident_id: str,
        plan_id: str,
        action: PlanAction,
        run_id: str = "default",
    ) -> dict[str, Any]:
        args = dict(action.args or {})
        rel = _manifest_relpath(action.target, args.get("path"))
        field = str(args.get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests")
        to_val = args.get("to_value", args.get("pool_size", args.get("after", 1024)))
        preserved_records = list(args.get("preserved_records") or [])
        preserved_commits = list(args.get("preserved_commits") or [])
        field_level = action.action == "field_level_change" or bool(args.get("field_level_only"))

        bare = self.ensure_repo(run_id=run_id, target=action.target, manifest_path=rel)
        existing_prs = pr_list(self.store, incident_id) if self.store else []
        pr_id = f"PR-{incident_id[4:]}-{action.id[4:]}"
        already = next((p for p in existing_prs if p.get("id") == pr_id), None)
        if already is not None:
            return already

        branch = f"remediate/{incident_id.lower()}-{action.id.lower()}"
        wt = _tmp_wt(bare.parent, f"wt-{pr_id}")
        _git(["clone", "--branch", "main", str(bare), str(wt)], cwd=bare.parent)
        _git(["checkout", "-B", branch], cwd=wt)

        fpath = wt / rel
        doc = yaml.safe_load(fpath.read_text(encoding="utf-8")) if fpath.exists() else {}
        if not isinstance(doc, dict):
            doc = {}

        before_val = _get_nested(doc, field)
        conflict_reason: str | None = None

        if not field_level and args.get("git_revert_sha"):
            rev = _git(["revert", "--no-edit", str(args["git_revert_sha"])], cwd=wt, check=False)
            if rev.returncode != 0:
                _git(["revert", "--abort"], cwd=wt, check=False)
                conflict_reason = f"git revert {args['git_revert_sha']} conflicted with later commit(s)" + (
                    f" ({', '.join(preserved_records or preserved_commits)})"
                    if (preserved_records or preserved_commits)
                    else ""
                )
                # Fall back to field-level change automatically on real conflict or fail cleanly
                _set_nested(doc, field, _coerce_value(to_val))
                fpath.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
                _git(["add", rel], cwd=wt)
                _commit(wt, f"fix({action.target}): field-level update preserving {preserved_records}")
        else:
            _set_nested(doc, field, _coerce_value(to_val))
            fpath.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
            _git(["add", rel], cwd=wt)
            msg = (
                f"fix({action.target}): set {field}={to_val} (preserving {', '.join(preserved_records)})"
                if preserved_records
                else f"revert({action.target}): restore {field} from {before_val} to {to_val}"
            )
            _commit(wt, msg)

        diff = _git(["diff", "main...HEAD"], cwd=wt).stdout.strip()
        head_sha = _git(["rev-parse", "--short=7", "HEAD"], cwd=wt).stdout.strip()
        _git(["push", "-u", "origin", branch, "--force"], cwd=wt)
        _rmtree(wt)

        title = (
            f"Field-level fix on {action.target} ({field} -> {to_val}, preserving {', '.join(preserved_records)})"
            if field_level or preserved_records
            else f"Revert regression on {action.target} ({field} -> {to_val})"
        )
        pr = {
            "id": pr_id,
            "incident_id": incident_id,
            "plan_id": plan_id,
            "run_id": run_id,
            "repo_path": str(bare),
            "manifest_path": rel,
            "branch": branch,
            "title": title,
            "head_sha": head_sha,
            "diff_summary": diff,
            "patch": {
                "target": action.target,
                "field": field,
                "before": before_val,
                "after": _coerce_value(to_val),
                "field_level_only": field_level,
                "preserved_records": preserved_records,
                "preserved_commits": preserved_commits,
            },
            "ci_status": "pending",
            "merged": False,
            "merge_commit": None,
            "conflict_reason": conflict_reason,
        }
        pr_upsert(self.store, pr)
        return pr

    def run_ci(self, pr: dict[str, Any]) -> dict[str, Any]:
        bare = Path(pr["repo_path"])
        rel = pr.get("manifest_path") or _manifest_relpath((pr.get("patch") or {}).get("target", "service"))
        branch = pr["branch"]
        show = _git(["show", f"{branch}:{rel}"], cwd=bare, check=False)
        ok = show.returncode == 0
        if ok:
            try:
                parsed = yaml.safe_load(show.stdout)
                ok = isinstance(parsed, dict) and bool(parsed)
            except yaml.YAMLError:
                ok = False
        updated = {**pr, "ci_status": "passing" if ok else "failed"}
        pr_upsert(self.store, updated)
        return updated

    def merge_pr(self, pr: dict[str, Any]) -> dict[str, Any]:
        if pr.get("merged") and pr.get("merge_commit"):
            return pr
        bare = Path(pr["repo_path"])
        branch = pr["branch"]
        wt = _tmp_wt(bare.parent, f"wt-merge-{pr['id']}")
        _git(["clone", "--branch", "main", str(bare), str(wt)], cwd=bare.parent)
        _git(["fetch", "origin", branch], cwd=wt)
        merge_res = _git(
            ["merge", "--no-ff", "FETCH_HEAD", "-m", f"Merge PR {pr['id']}: {pr['title']}"],
            cwd=wt,
            check=False,
        )
        if merge_res.returncode != 0:
            _git(["merge", "--abort"], cwd=wt, check=False)
            _rmtree(wt)
            failed = {
                **pr,
                "merged": False,
                "ci_status": "conflict",
                "conflict_reason": merge_res.stderr.strip(),
            }
            pr_upsert(self.store, failed)
            return failed

        merge_sha = _git(["rev-parse", "--short=7", "HEAD"], cwd=wt).stdout.strip()
        _git(["push", "origin", "main"], cwd=wt)
        _rmtree(wt)

        # If immediate sync (non-slow controller), reflect desired Git state into sim_cluster_state only after sync,
        # OR leave controller sync to GitOpsSimulator / await_gitops_sync step.
        merged_pr = {**pr, "merged": True, "ci_status": "passing", "merge_commit": merge_sha}
        pr_upsert(self.store, merged_pr)
        return merged_pr

    def apply(self, action: PlanAction, dry_run: bool, key: str) -> ActionOutcome:
        if not dry_run and key in self._mem_applied:
            prev = self._mem_applied[key]
            return ActionOutcome(
                status="replayed",
                before=prev.before,
                after=prev.after,
                detail=f"idempotent git_pr replay for key {key}",
                evidence_label="implemented",
            )

        args = dict(action.args or {})
        run_id = str(args.get("run_id") or "default")
        incident_id = str(args.get("incident_id") or "INC-GITPR2")
        plan_id = str(args.get("plan_id") or "PLAN-GITPR2")
        field = str(args.get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests")
        to_val = args.get("to_value", args.get("pool_size", args.get("after", 1024)))
        before_val = self.read_live(action.target, field)

        if dry_run:
            return ActionOutcome(
                status="dry_run",
                before={field: before_val, "target": action.target},
                after={field: to_val, "target": action.target},
                detail=f"dry-run git_pr for {action.target} ({field} -> {to_val})",
                evidence_label="simulated",
            )

        if action.action in ("circuit_break_single_route", "shed_load", "refresh", "roll_back"):
            service = str(args.get("service") or action.target.partition("/")[2] or "payments-api")
            sim_state_set(
                self.store,
                action.target,
                service,
                {field: to_val, "fields": {field: to_val}, "healthy": str(to_val) != "0"},
            )
            out = ActionOutcome(
                status="applied",
                before={field: before_val, "object": action.target},
                after={field: to_val, "object": action.target},
                detail=f"applied runtime mitigation {action.action} on {action.target}",
                evidence_label="simulated",
            )
            self._mem_applied[key] = out
            return out

        pr = self.open_pr(incident_id=incident_id, plan_id=plan_id, action=action, run_id=run_id)
        pr = self.run_ci(pr)
        if pr["ci_status"] != "passing":
            return ActionOutcome(
                status="failed",
                before={field: before_val, "pr_id": pr["id"]},
                after=None,
                detail=f"PR {pr['id']} CI failed",
                evidence_label="implemented",
            )
        pr = self.merge_pr(pr)
        out = ActionOutcome(
            status="applied" if pr.get("merged") else "failed",
            before={field: pr["patch"].get("before"), "pr_id": pr["id"]},
            after={
                field: pr["patch"].get("after"),
                "pr_id": pr["id"],
                "branch": pr["branch"],
                "merge_commit": pr.get("merge_commit"),
                "preserved_records": pr["patch"].get("preserved_records", []),
            },
            detail=f"merged PR {pr['id']} ({pr.get('merge_commit')}) in bare repo {pr['repo_path']}",
            evidence_label="implemented",
        )
        self._mem_applied[key] = out
        return out

    def compensate(self, action: PlanAction) -> ActionOutcome:
        args = dict(action.args or {})
        incident_id = str(args.get("incident_id") or "INC-GITPR2")
        field = str(args.get("field") or "trafficPolicy.connectionPool.http.http1MaxPendingRequests")
        prs = pr_list(self.store, incident_id) if self.store else []
        merged = next((p for p in reversed(prs) if p.get("merged") and p.get("merge_commit")), None)
        if merged is None:
            return ActionOutcome(
                status="applied",
                before={field: self.read_live(action.target, field)},
                after={field: args.get("from_value")},
                detail=f"compensated non-merged action {action.action} cleanly",
                evidence_label="implemented",
            )

        bare = Path(merged["repo_path"])
        wt = _tmp_wt(bare.parent, f"wt-comp-{merged['id']}")
        _git(["clone", "--branch", "main", str(bare), str(wt)], cwd=bare.parent)
        _git(["revert", "-m", "1", "--no-edit", str(merged["merge_commit"])], cwd=wt, check=False)
        rev_sha = _git(["rev-parse", "--short=7", "HEAD"], cwd=wt).stdout.strip()
        _git(["push", "origin", "main"], cwd=wt)
        _rmtree(wt)
        return ActionOutcome(
            status="applied",
            before={"merge_commit": merged["merge_commit"]},
            after={"revert_commit": rev_sha, "pr_id": merged["id"]},
            detail=f"reverted PR {merged['id']} merge {merged['merge_commit']} with {rev_sha}",
            evidence_label="implemented",
        )

"""GitPython ChangeEvent adapter ('git_local'): reads commits, author/committer/signed/squash and YAML field diffs."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import git
import yaml

from core.config import ConfigBundle
from core.models.telemetry import ChangeEvent

_SQUASH_RE = re.compile(r"\(#\d+\)")


def _flatten_yaml(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, (dict, list)):
                out.update(_flatten_yaml(v, key))
            else:
                out[key] = v
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            out.update(_flatten_yaml(item, f"{prefix}[{idx}]"))
    elif prefix:
        out[prefix] = obj
    return out


def _yaml_field_diffs(old_text: str, new_text: str) -> list[tuple[str, Any, Any, str | None, str | None]]:
    old_doc = yaml.safe_load(old_text) or {}
    new_doc = yaml.safe_load(new_text) or {}
    kind = new_doc.get("kind") or old_doc.get("kind")
    name = (new_doc.get("metadata") or {}).get("name") or (old_doc.get("metadata") or {}).get("name")
    old_flat = _flatten_yaml(old_doc.get("spec", old_doc))
    new_flat = _flatten_yaml(new_doc.get("spec", new_doc))
    diffs: list[tuple[str, Any, Any, str | None, str | None]] = []
    for k in sorted(set(old_flat) | set(new_flat)):
        ov, nv = old_flat.get(k), new_flat.get(k)
        if ov != nv:
            diffs.append((k, ov, nv, kind, name))
    return diffs


class GitLocalChangeAdapter:
    def __init__(self, cfg: ConfigBundle, repo_root: str | Path | None = None) -> None:
        self.cfg = cfg
        base = Path(repo_root or cfg.adapters.endpoints.get("git_sim_root", "data/git-sim"))
        self.root = base

    def _find_repos(self) -> list[git.Repo]:
        if not self.root.exists():
            return []
        repos: list[git.Repo] = []
        if (self.root / ".git").exists() or (self.root / "HEAD").exists():
            repos.append(git.Repo(self.root))
            return repos
        for sub in sorted(self.root.rglob("*.git")):
            try:
                repos.append(git.Repo(sub))
            except git.InvalidGitRepositoryError:
                continue
        if not repos:
            for sub in sorted(self.root.iterdir()):
                if sub.is_dir() and (sub / ".git").exists():
                    repos.append(git.Repo(sub))
        return repos

    def _commits_as_changes(self) -> list[ChangeEvent]:
        out: list[ChangeEvent] = []
        for repo in self._find_repos():
            try:
                commits = list(repo.iter_commits())
            except ValueError:
                continue
            for c in commits:
                signed = bool(getattr(c, "gpgsig", None))
                msg = (c.message or "").strip()
                squash = len(c.parents) > 1 or bool(_SQUASH_RE.search(msg))
                author = c.author.email or c.author.name
                merged_by = c.committer.email or c.committer.name
                committed_at = datetime.fromtimestamp(c.committed_date, tz=UTC)
                parent = c.parents[0] if c.parents else None
                diffs = parent.diff(c, create_patch=False) if parent else []
                if not diffs:
                    out.append(
                        ChangeEvent(
                            id=c.hexsha[:7],
                            source="git",
                            repository=repo.working_dir or str(repo.git_dir),
                            commit_sha=c.hexsha[:7],
                            author=author,
                            merged_by=merged_by,
                            signed=signed,
                            squash=squash,
                            message=msg,
                            committed_at=committed_at,
                        )
                    )
                    continue
                for d in diffs:
                    fpath = d.b_path or d.a_path or ""
                    old_txt = (
                        d.a_blob.data_stream.read().decode("utf-8", errors="replace") if d.a_blob else ""
                    )
                    new_txt = (
                        d.b_blob.data_stream.read().decode("utf-8", errors="replace") if d.b_blob else ""
                    )
                    if fpath.endswith((".yaml", ".yml")):
                        field_diffs = _yaml_field_diffs(old_txt, new_txt)
                    else:
                        field_diffs = []
                    if not field_diffs:
                        out.append(
                            ChangeEvent(
                                id=c.hexsha[:7],
                                source="git",
                                repository=str(repo.git_dir),
                                path=fpath,
                                commit_sha=c.hexsha[:7],
                                author=author,
                                merged_by=merged_by,
                                signed=signed,
                                squash=squash,
                                message=msg,
                                committed_at=committed_at,
                            )
                        )
                    else:
                        for idx, (fld, ov, nv, kind, name) in enumerate(field_diffs):
                            cid = c.hexsha[:7] if idx == 0 else f"{c.hexsha[:7]}:{idx}"
                            out.append(
                                ChangeEvent(
                                    id=cid,
                                    source="git",
                                    repository=str(repo.git_dir),
                                    path=fpath,
                                    object_kind=kind,
                                    object_name=name,
                                    field=fld,
                                    previous_value=str(ov) if ov is not None else None,
                                    current_value=str(nv) if nv is not None else None,
                                    commit_sha=c.hexsha[:7],
                                    author=author,
                                    merged_by=merged_by,
                                    signed=signed,
                                    squash=squash,
                                    message=msg,
                                    committed_at=committed_at,
                                )
                            )
        return out

    def list_changes(
        self,
        start: datetime,
        end: datetime,
        sources: list[str] | None = None,
        object: str | None = None,
        run_id: str | None = None,
    ) -> list[ChangeEvent]:
        _ = run_id
        if sources and "git" not in sources:
            return []
        s_utc = start.astimezone(UTC) if start.tzinfo else start.replace(tzinfo=UTC)
        e_utc = end.astimezone(UTC) if end.tzinfo else end.replace(tzinfo=UTC)
        out: list[ChangeEvent] = []
        for ce in self._commits_as_changes():
            ts = ce.last_touch()
            if ts and (ts < s_utc or ts > e_utc):
                continue
            if object and object not in (
                f"{ce.object_kind}/{ce.object_name}",
                ce.object_name or "",
                ce.path or "",
            ):
                continue
            out.append(ce)
        return out

    def get_revision(self, revision_id: str, run_id: str | None = None) -> ChangeEvent | None:
        _ = run_id
        for ce in self._commits_as_changes():
            if ce.id == revision_id or ce.commit_sha == revision_id:
                return ce
        return None

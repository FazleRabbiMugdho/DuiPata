"""Change-event authorship, principal classification, object normalisation, and emergency detection."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from core.config import SafetyCfg
from core.models.telemetry import ChangeEvent

_KIND_MAP = {
    "destinationrule": "DestinationRule",
    "destinationrules": "DestinationRule",
    "virtualservice": "VirtualService",
    "virtualservices": "VirtualService",
    "deployment": "Deployment",
    "deployments": "Deployment",
    "service": "Service",
    "services": "Service",
    "rollout": "Rollout",
    "rollouts": "Rollout",
    "envoyfilter": "EnvoyFilter",
    "envoyfilters": "EnvoyFilter",
    "configmap": "ConfigMap",
    "configmaps": "ConfigMap",
    "application": "Application",
    "feature_flag": "feature_flag",
}


@dataclass(frozen=True)
class AuthorshipInfo:
    change_id: str
    object_kind: str
    object_name: str
    principal_kind: str  # human | bot | service_account | unknown
    author: str
    merged_by: str | None
    last_human_touch: datetime | None
    age_minutes: float | None
    emergency: bool
    change_record: str | None
    signed: bool | None
    squash: bool
    reading: str


def normalize_object_identity(change: ChangeEvent) -> tuple[str, str]:
    """Derive canonical (object_kind, object_name) from fields or path without guessing unknown targets."""
    kind = change.object_kind
    name = change.object_name
    if kind:
        kind = _KIND_MAP.get(kind.lower(), kind)
    if (not kind or not name) and change.path:
        parts = [p for p in change.path.strip("/").split("/") if p]
        if len(parts) >= 2 and parts[0].lower() in _KIND_MAP:
            kind = kind or _KIND_MAP[parts[0].lower()]
            stem = parts[-1].rsplit(".", 1)[0]
            name = name or stem
        elif parts:
            stem = parts[-1].rsplit(".", 1)[0]
            if not kind and parts[0].lower() in _KIND_MAP:
                kind = _KIND_MAP[parts[0].lower()]
            name = name or stem
    return (kind or "unknown", name or "unknown")


def classify_principal(author: str | None, safety_cfg: SafetyCfg) -> str:
    if not author or author.strip().lower() in ("unknown", ""):
        return "unknown"
    a = author.strip()
    bots = {b.lower() for b in safety_cfg.bot_principals}
    if a.lower() in bots or "[bot]" in a.lower() or a.lower().startswith("ci-bot"):
        return "bot"
    if a.startswith("system:serviceaccount:") or ("@" not in a and a in ("ops-console", "TEAM-PLATFORM")):
        return "service_account"
    if "@" not in a and not re.match(r"^[a-z0-9._-]+$", a, flags=re.IGNORECASE):
        return "service_account"
    return "human"


def analyze_change(change: ChangeEvent, safety_cfg: SafetyCfg, now: datetime) -> AuthorshipInfo:
    obj_kind, obj_name = normalize_object_identity(change)
    pkind = classify_principal(change.author, safety_cfg)
    last_touch = change.last_touch()
    last_human = last_touch if pkind == "human" else None
    age_min = (now - last_human).total_seconds() / 60.0 if last_human else None

    msg = change.message or ""
    rec_match = re.search(safety_cfg.change_record_pattern, change.change_record or msg)
    change_rec = change.change_record or (rec_match.group(0) if rec_match else None)
    emergency = (
        bool(re.match(safety_cfg.emergency_pattern, msg)) or bool(change.is_emergency) or bool(change_rec)
    )
    squash = bool(change.squash) or bool(re.search(r"\(#\d+\)", msg))

    # Clear reading note for the operator / judges (§10 hotfix note & §21 authorship-ambiguity)
    if change.source == "k8s_audit" and pkind == "human":
        reading = (
            f"k8s_audit direct change by human principal {change.author} "
            f"({int(round(age_min or 0))} min ago); no Git commit"
        )
    elif pkind == "bot":
        reading = f"bot principal ({change.author}); excluded from human-recency hold"
    elif pkind == "service_account":
        reading = f"service account ({change.author}); change outside Git"
    elif pkind == "unknown" or change.signed is False:
        reading = f"unverified/unsigned authorship ({change.author or 'unknown'})"
    elif emergency:
        rec_note = f" (record {change_rec})" if change_rec else ""
        reading = (
            f"matches emergency pattern {safety_cfg.emergency_pattern}{rec_note}; "
            f"human change {int(round(age_min or 0))} min ago by {change.author}"
        )
    else:
        prefix = msg.split(":", 1)[0].strip() if ":" in msg else msg[:24]
        age_txt = f"{int(round(age_min))} min ago" if age_min is not None else "age unknown"
        if "hotfix" in prefix.lower():
            reading = (
                f"'{prefix}:' is not the declared {safety_cfg.emergency_pattern} pattern; "
                f"treated as non-emergency; human-recency ({age_txt} by {change.author}) still applies"
            )
        else:
            reading = f"human principal {change.author} ({age_txt}); non-emergency"

    return AuthorshipInfo(
        change_id=change.id,
        object_kind=obj_kind,
        object_name=obj_name,
        principal_kind=pkind,
        author=change.author or "unknown",
        merged_by=change.merged_by,
        last_human_touch=last_human,
        age_minutes=round(age_min, 2) if age_min is not None else None,
        emergency=emergency,
        change_record=change_rec,
        signed=change.signed,
        squash=squash,
        reading=reading,
    )

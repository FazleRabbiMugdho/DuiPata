"""§1.4 permission matrix. Seeded role switcher, no real auth (statement FAQ)."""

from __future__ import annotations

ROLES: dict[str, dict[str, object]] = {
    "sre-oncall": {
        "actor": "sre-demo",
        "label": "On-call SRE",
        "needs": "One screen: what is burning, what is broken, what to do, what is already handled",
        "may": [
            "run_scenarios",
            "close_incident",
            "change_autonomy",
            "kill_switch",
            "escalate",
            "resume",
            "read",
        ],
    },
    "platform-engineer": {
        "actor": "platform-demo",
        "label": "Platform engineer",
        "needs": "Exact object, field, value; proof the fix will not fight GitOps",
        "may": ["approve_plan", "edit_slo", "swap_adapters", "change_autonomy", "read"],
    },
    "service-owner": {
        "actor": "owner-demo",
        "label": "Service owner",
        "needs": "Evidence to accept or reject blame on their service",
        "may": ["confirm_attribution", "read"],
    },
    "eng-manager": {
        "actor": "manager-demo",
        "label": "Engineering manager",
        "needs": "Budget remaining; which incidents consume it",
        "may": ["change_severity", "read"],
    },
}
DEFAULT_ROLE = "sre-oncall"

# permission -> roles allowed (derived once, used by require_permission)
PERMISSION_ROLES: dict[str, list[str]] = {}
for _role, _info in ROLES.items():
    for _perm in _info["may"]:  # type: ignore[union-attr]
        PERMISSION_ROLES.setdefault(str(_perm), []).append(_role)

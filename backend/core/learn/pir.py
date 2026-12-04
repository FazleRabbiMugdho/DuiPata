"""Post-Incident Review (PIR) Markdown generator (R14): deterministic synthesis from event history in BST."""

from __future__ import annotations

from datetime import UTC, timedelta
from typing import Any

from core.events import EventBase
from core.models.learn import Correction


def _bst(ts: Any) -> str:
    if ts is None:
        return "unknown"
    if hasattr(ts, "astimezone"):
        aware = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
        return (aware.astimezone(UTC) + timedelta(hours=6)).strftime("%Y-%m-%d %H:%M:%S BST")
    return str(ts)


def generate_pir_markdown(
    incident_id: str,
    events: list[EventBase],
    corrections: list[Correction] | None = None,
    incident_row: dict[str, Any] | None = None,
) -> str:
    """Build a complete Post-Incident Review markdown document from the incident's immutable event stream."""
    summary = (incident_row or {}).get("summary", f"Incident {incident_id}")
    status = (incident_row or {}).get("status", "UNKNOWN")
    severity = (incident_row or {}).get("severity", "UNATTRIBUTED")

    lines: list[str] = [
        f"# Post-Incident Review — {incident_id}",
        "",
        f"- **Summary:** {summary}",
        f"- **Final / Current Status:** `{status}`",
        f"- **Severity:** `{severity}`",
        "",
        "## 1. Timeline (BST, UTC+6)",
        "",
        "| Time (BST) | Event | Actor (`role`) | Decision Source | Detail |",
        "|---|---|---|---|---|",
    ]

    attributions: list[dict[str, Any]] = []
    refusals: list[str] = []
    unknowns: list[str] = []
    budget_consumed: str = "not recorded"
    indicator_summary: str = "not recorded"

    for ev in events:
        t = ev.type  # type: ignore[attr-defined]
        p = ev.payload
        note = str(p.get("note") or "")
        lines.append(
            f"| {_bst(ev.ts)} | `{t}` | `{ev.actor}` (`{ev.role}`) | `{ev.decision_source}` | {note or '—'} |"
        )

        if t == "indicator_computed":
            sli = p.get("sli") or p
            if isinstance(sli, dict) and "error_rate" in sli:
                indicator_summary = (
                    f"SLI {sli.get('sli', 0):.4f}, error rate {sli.get('error_rate', 0):.2%}, "
                    f"single-window burn {sli.get('single_window_burn', 0)}x"
                )
        elif t == "cause_attributed":
            attr = p.get("attribution") or {}
            attributions.append(attr)
            unknowns.extend(attr.get("unknowns") or [])
        elif t == "cause_declined":
            nr = p.get("needs_review") or {}
            unknowns.extend(nr.get("missing") or [])
        elif t in ("action_refused", "closure_refused", "guardrail_rejected"):
            refusals.append(f"- `{t}` by `{ev.actor}` ({ev.decision_source}): {p.get('reason') or note}")
        elif t == "incident_resolved":
            bc = p.get("budget_consumed")
            bpct = p.get("budget_consumed_pct")
            if bc is not None:
                budget_consumed = f"{bc} requests ({bpct}% of 30d budget)" if bpct is not None else str(bc)

    lines.extend(["", "## 2. Detection & Indicator", "", f"- {indicator_summary}", ""])
    lines.extend(["## 3. Attribution & Evidence", ""])
    if attributions:
        attr = attributions[-1]
        flds = ", ".join(
            f"`{f.get('field')}` (`{f.get('previous_value')}` -> `{f.get('current_value')}`)"
            for f in (attr.get("fields") or [])
        )
        lines.append(
            f"- **Target:** `{attr.get('object_kind')}/{attr.get('object_name')}` ({flds or attr.get('mechanism')})"
        )
        lines.append(f"- **Mechanism:** `{attr.get('mechanism')}` — {attr.get('support_text', '')}")
        lines.append(
            f"- **Evidence IDs:** {', '.join(f'`{i}`' for i in (attr.get('evidence_ids') or [])) or 'none'}"
        )
        for ro in attr.get("ruled_out") or []:
            lines.append(f"- **Ruled out:** {ro.get('what')} — {ro.get('why')}")
    else:
        lines.append("- No confirmed attribution (declined or pending review).")

    lines.extend(["", "## 4. Refusals & Guardrails", ""])
    lines.extend(refusals or ["- None."])

    lines.extend(["", "## 5. Error Budget Consumed", "", f"- {budget_consumed}", ""])
    lines.extend(["## 6. Unknowns & Gaps", ""])
    unique_unk = list(dict.fromkeys(unknowns))
    lines.extend([f"- {u}" for u in unique_unk] or ["- None recorded."])

    inc_corrs = [c for c in (corrections or []) if c.incident_id == incident_id]
    lines.extend(["", "## 7. Operator Corrections", ""])
    if inc_corrs:
        for c in inc_corrs:
            lines.append(f"- `{c.id}` (`{c.kind}`, pattern `{c.pattern_key}`) by `{c.actor}`: {c.rationale}")
    else:
        lines.append("- None recorded.")

    return "\n".join(lines) + "\n"

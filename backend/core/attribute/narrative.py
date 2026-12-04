"""Operator narrative builder & post-check (§7 #4, Prompt 2).

Input = verified facts and Hypothesis Court results only (never raw untrusted logs/commits).
Output = 5 lines (what burns, what is broken, what DuiPata will do, what it will not do and why, Unknown:),
each sentence ending with [evidence ids]. Post-check strips unknown IDs and any %/probability claims.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from core.models.attribution import Attribution, NeedsReview
from core.models.evidence import EvidenceSet

_CITED_ID_RE = re.compile(r"\b(?:MET|CTR|LOG|SPN|CFG|K8S|FLAG|GITOPS)-[A-Za-z0-9_-]+\b|\b[0-9a-f]{7,12}\b")
_PCT_RE = re.compile(r"\b\d+(?:\.\d+)?\s*%")
_PROB_NUM_RE = re.compile(
    r"\b(?:likely|confident|confidence|probability|probable|certain)\b[^.\n]{0,30}\b\d+|\b\d+(?:\.\d+)?\s*%[^.\n]{0,30}\b(?:likely|confident|probab)",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class NarrativeResult:
    lines: list[str]
    text: str
    stripped_sentences: list[str]
    source: str  # "llm" | "rules"


def post_check_narrative(
    raw_lines: list[str],
    known_evidence_ids: set[str],
    unknowns: list[str],
) -> tuple[list[str], list[str]]:
    """Strip any sentence citing an unknown evidence ID or containing probability/% confidence claims."""
    kept: list[str] = []
    stripped: list[str] = []

    for line in raw_lines:
        clean = line.strip()
        if not clean:
            continue
        # Keep Unknown: header but sanitize sentences inside it
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", clean)
        kept_sents: list[str] = []
        for s in sentences:
            cited = set(_CITED_ID_RE.findall(s))
            unknown_cited = [eid for eid in cited if eid not in known_evidence_ids]
            # Check for forbidden probability/% claims (note: SLI/error rates in line 1 are allowed only if not next to probability words;
            # Prompt 2 specifically says: remove any sentence citing an unknown ID or containing % or probability word next to a number)
            has_pct_confidence = bool(_PROB_NUM_RE.search(s)) or (
                bool(_PCT_RE.search(s))
                and any(w in s.lower() for w in ("confident", "likely", "probab", "certain", "sure"))
            )
            # Also reject standalone confidence percentage claims like "97% confident" or "confidence: 97%"
            if "%" in s and not any(
                k in s.lower() for k in ("sli", "error rate", "budget", "objective", "canary", "shed")
            ):
                has_pct_confidence = True
            if unknown_cited or has_pct_confidence:
                stripped.append(s)
            else:
                kept_sents.append(s)
        if kept_sents:
            kept.append(" ".join(kept_sents))

    if not any(ln.lower().startswith("unknown:") for ln in kept):
        unk_txt = "; ".join(unknowns) if unknowns else "none observed in current window"
        kept.append(f"Unknown: {unk_txt}.")

    return kept, stripped


def build_template_narrative(
    *,
    sli_summary: dict[str, Any],
    attribution: Attribution | None,
    needs_review: NeedsReview | None,
    evidence: EvidenceSet,
    authorship_reading: str | None = None,
    will_not_do: str | None = None,
) -> list[str]:
    """Deterministic 5-line narrative from verified facts only."""
    ev_sample = []
    if evidence.metrics:
        ev_sample.append(evidence.metrics[0].id)
    if evidence.logs:
        ev_sample.append(evidence.logs[0].id)
    if evidence.spans:
        ev_sample.append(evidence.spans[0].id)

    burn = sli_summary.get("single_window_burn", 0)
    err_rate = sli_summary.get("error_rate", 0.0)
    svc = sli_summary.get("service", "payments-api")
    m_cite = f"[{evidence.metrics[0].id}]" if evidence.metrics else "[no-metric]"

    line1 = f"Burning: {svc} user-visible error rate {err_rate:.2%} ({burn}x burn vs objective). {m_cite}"

    if attribution is not None:
        fields_txt = (
            ", ".join(f"{f.field} ({f.previous_value} -> {f.current_value})" for f in attribution.fields)
            or attribution.mechanism
        )
        chg_txt = f" via {attribution.change_event.id}" if attribution.change_event else ""
        cites = ", ".join(attribution.evidence_ids[:4]) or "none"
        ro_txt = attribution.ruled_out[0].what if attribution.ruled_out else "none"
        line2 = (
            f"Broken: {attribution.object_kind}/{attribution.object_name} {fields_txt}{chg_txt} "
            f"({attribution.mechanism}; {attribution.support_text}; ruled out: {ro_txt}). [{cites}]"
        )
        line3 = (
            f"Will do: Propose ladder remediation targeting {attribution.object_kind}/{attribution.object_name} "
            f"subject to safety-chain approval. [{cites}]"
        )
    elif needs_review is not None:
        line2 = f"Broken: UNATTRIBUTED — {needs_review.question} [{', '.join(ev_sample) or 'none'}]"
        line3 = "Will do: Hold in NEEDS_REVIEW and request operator input before any plan. [none]"
    else:
        line2 = f"Broken: No active fault attributed. [{', '.join(ev_sample) or 'none'}]"
        line3 = "Will do: Monitor indicator without automated mutation. [none]"

    refusal_reason = (
        will_not_do
        or authorship_reading
        or "Will not restart healthy caller payments-api or bypass safety-chain gates"
    )
    line4 = f"Will not do: {refusal_reason}. [{attribution.change_event.id if attribution and attribution.change_event else (ev_sample[0] if ev_sample else 'none')}]"

    unk_items = list(attribution.unknowns) if attribution else []
    if needs_review and needs_review.missing:
        unk_items.extend(needs_review.missing)
    for g in evidence.gaps:
        g_txt = f"{g.what} ({g.why})"
        if g_txt not in unk_items:
            unk_items.append(g_txt)
    line5 = f"Unknown: {'; '.join(dict.fromkeys(unk_items)) if unk_items else 'no unverified telemetry gaps reported'}."
    return [line1, line2, line3, line4, line5]


def generate_narrative(
    *,
    reasoning_port: Any | None,
    sli_summary: dict[str, Any],
    attribution: Attribution | None,
    needs_review: NeedsReview | None,
    evidence: EvidenceSet,
    known_evidence_ids: set[str],
    authorship_reading: str | None = None,
    will_not_do: str | None = None,
) -> NarrativeResult:
    """Build 5-line narrative via Reasoning port if available, falling back to template + strict post-check."""
    template_lines = build_template_narrative(
        sli_summary=sli_summary,
        attribution=attribution,
        needs_review=needs_review,
        evidence=evidence,
        authorship_reading=authorship_reading,
        will_not_do=will_not_do,
    )
    raw_lines = template_lines
    source = "rules"

    if reasoning_port is not None:
        facts = {
            "sli": sli_summary,
            "attribution": attribution.model_dump(mode="json") if attribution else None,
            "needs_review": needs_review.model_dump(mode="json") if needs_review else None,
            "known_evidence_ids": sorted(known_evidence_ids),
            "gaps": [g.model_dump(mode="json") for g in evidence.gaps],
            "authorship_reading": authorship_reading,
        }
        try:
            out = reasoning_port.narrate(facts)
            if getattr(out, "text", ""):
                candidate_lines = [ln.strip() for ln in str(out.text).splitlines() if ln.strip()]
                if len(candidate_lines) >= 3:
                    raw_lines = candidate_lines
                    source = "llm"
        except Exception:
            raw_lines = template_lines
            source = "rules"

    unk = list(attribution.unknowns) if attribution else (list(needs_review.missing) if needs_review else [])
    checked, stripped = post_check_narrative(raw_lines, known_evidence_ids, unk)
    if len(checked) < 2:
        checked, _ = post_check_narrative(template_lines, known_evidence_ids, unk)
        source = "rules"
    return NarrativeResult(lines=checked, text="\n".join(checked), stripped_sentences=stripped, source=source)

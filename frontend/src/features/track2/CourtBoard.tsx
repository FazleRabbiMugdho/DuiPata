"use client"

import { useState } from "react"
import { useParams } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  BstTime,
  DecisionSourceTag,
  DegradedBanner,
  EmptyState,
  EvidenceChip,
  EvidenceLabel,
  Ground,
  KitIcon,
  PageHeader,
  SampleTag,
  TwoVoice,
  sourceOf,
} from "@/components/domain"
import { LIVE_INTERVAL_MS } from "@/lib/api/query"
import { cn } from "@/lib/utils"
import { mocks } from "@/mocks"
import { useStore } from "@/store"
import {
  fetchTrack2Json,
  makeEvidenceRef,
  splitNarrativeEvidence,
  type AttributionDetailResponse,
} from "./api"

function fallbackDetail(incidentId: string): AttributionDetailResponse {
  const attr = mocks.attribution
  const ch = attr.change_event
  return {
    incident_id: incidentId,
    status: "AWAITING_APPROVAL",
    decision_source: "ai_proposed",
    court: mocks.court,
    attribution: attr,
    needs_review: null,
    flags_table: [
      { reporter: "source", response_flags: "UO", status_code: 503, upstream: "ledger-service", count: 4260 },
      { reporter: "destination", response_flags: "-", status_code: 200, upstream: "ledger-service", count: 25740 },
    ],
    discriminators: ["UO_source_without_dest"],
    sources_searched: ["git", "gitops", "k8s_audit", "feature_flag"],
    authorship_reading: ch
      ? `commit ${ch.commit_sha ?? ch.id} (${ch.source}) by ${ch.author ?? "unknown"}`
      : null,
    reused_corrections: [],
    narrative: [
      "payments-api 503 rate reached 14.2% at 02:00 BST after pending queue overflow [MET-A3] [MET-A4].",
      "Source proxies logged upstream overflow (UO) while callee ledger-service returned 0 errors [LOG-A1] [SPN-A3].",
      `DestinationRule/ledger-service http1MaxPendingRequests was lowered from 1024 to 10 by ${ch?.author ?? "human"} [${ch?.id ?? "CFG-014b"}].`,
      "Ruled out: ledger-service down (8/8 pods ready [MET-A8]) and retry amplification.",
      "Unknown: pod health of ledger-service was not queryable in this window.",
    ],
    ai_unavailable: false,
    sample: true,
  }
}

export function CourtBoard({ embedded }: { embedded?: boolean }) {
  const params = useParams<{ id?: string }>()
  const incidentId = params?.id ?? mocks.incident.id
  const queryClient = useQueryClient()
  const role = useStore((s) => s.role)
  const selectedHypothesisId = useStore((s) => s.selectedHypothesisId)

  const [showCorrectForm, setShowCorrectForm] = useState(false)
  const [correctObjKind, setCorrectObjKind] = useState("DestinationRule")
  const [correctObjName, setCorrectObjName] = useState("")
  const [correctMechanism, setCorrectMechanism] = useState("")
  const [correctField, setCorrectField] = useState("")
  const [rationale, setRationale] = useState("")
  const [actionError, setActionError] = useState<string | null>(null)
  const [actionFeedback, setActionFeedback] = useState<string | null>(null)

  const canAct = role === "service-owner" || role === "platform-engineer"

  const { data, isLoading } = useQuery<AttributionDetailResponse>({
    queryKey: ["track2", "attribution-detail", incidentId],
    queryFn: async () => {
      try {
        return await fetchTrack2Json<AttributionDetailResponse>(`/incidents/${incidentId}/attribution/detail`)
      } catch {
        return fallbackDetail(incidentId)
      }
    },
    refetchInterval: LIVE_INTERVAL_MS,
  })

  const detail = data ?? fallbackDetail(incidentId)
  const isSample = Boolean(detail.sample)
  const court = detail.court ?? []
  const activeEntry =
    court.find((c) => c.hypothesis.id === selectedHypothesisId) ??
    court.find((c) => c.verdict === "SUPPORTED") ??
    court[0] ??
    null
  const attr = detail.attribution
  const decisionSource = sourceOf(detail.decision_source ?? "ai_proposed") ?? "ai_proposed"

  const decisionMutation = useMutation({
    mutationFn: async (body: {
      decision: "confirm" | "correct" | "decline"
      object_kind?: string
      object_name?: string
      mechanism?: string
      field?: string
      rationale?: string
    }) => {
      return await fetchTrack2Json<{ incident_id: string; decision: string; status: string }>(
        `/incidents/${incidentId}/attribution`,
        { method: "POST", body: JSON.stringify(body) },
      )
    },
    onSuccess: (res) => {
      setActionError(null)
      setActionFeedback(`Recorded '${res.decision}' decision (incident status: ${res.status}).`)
      setShowCorrectForm(false)
      setRationale("")
      void queryClient.invalidateQueries({ queryKey: ["track2", "attribution-detail", incidentId] })
    },
    onError: (err: unknown) => {
      const msg = err instanceof Error ? err.message : "Failed to submit attribution decision"
      setActionError(msg)
    },
  })

  const maxSignals = Math.max(
    1,
    ...court.map((entry) => entry.checks.length),
  )

  return (
    <div className={cn("space-y-6", !embedded && "dp-wm-terrace")}>
      {!embedded ? (
        <>
          <Ground name="ledger" />
          <PageHeader
            eyebrow={`S4 Attribution & Hypothesis Court · ${incidentId}`}
            title={<TwoVoice machine="The model proposes." human="The court checks." />}
            lead="Candidate causes judged against config-driven predicted signals — support is a count, never a probability."
            actions={isSample ? <SampleTag /> : undefined}
          />
        </>
      ) : isSample ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <SampleTag />
          <span>Showing bundled sample court data for {incidentId}; live backend data appears once ingested.</span>
        </div>
      ) : null}

      {/* Degraded AI fallback notice with preserved input (S4 / §8) */}
      {detail.ai_unavailable ? (
        <div className="space-y-3 rounded-lg border border-sev-2 bg-sev-2-bg p-4">
          <DegradedBanner variant="ai-unavailable" className="border-0 bg-transparent px-0 py-0" />
          <div className="flex flex-wrap items-start gap-4">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src="/illustrations/A2.svg" alt="" width={112} height={84} className="h-20 w-auto shrink-0" />
            <div className="min-w-0 flex-1 space-y-2 text-sm">
              <p className="font-medium text-ink">
                Deterministic rules evaluated telemetry without dropping your context. Review evidence manually before confirming.
              </p>
              {detail.preserved_input ? (
                <details className="rounded border border-line bg-surface p-2 text-xs">
                  <summary className="cursor-pointer font-mono font-medium">Preserved operator / evidence input</summary>
                  <pre className="mt-2 overflow-x-auto font-mono text-[11px] leading-relaxed">
                    {JSON.stringify(detail.preserved_input, null, 2)}
                  </pre>
                </details>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}

      {/* Reused operator corrections banner (R15) */}
      {detail.reused_corrections && detail.reused_corrections.length > 0 ? (
        <section
          aria-label="Reused prior corrections"
          className="rounded-md border border-human/50 bg-surface-2 p-3 text-sm"
        >
          <div className="flex flex-wrap items-center gap-2 font-medium text-ink">
            <KitIcon name="dp-reseed" size={16} />
            <span>Prior human corrections matched this pattern:</span>
            <EvidenceLabel kind="measured" />
          </div>
          <ul className="mt-2 space-y-1 text-xs text-muted-foreground">
            {detail.reused_corrections.map((c) => (
              <li key={c.id} className="font-mono">
                {c.pattern_key} → {c.object_kind}/{c.object_name} ({c.rationale})
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {/* C11 Needs Review / Declined card */}
      {detail.needs_review ? (
        <section
          aria-label="Needs human review"
          className="rounded-md border-2 border-dashed border-human bg-surface p-4 space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <KitIcon name="dp-needs-review" size={20} className="text-human" />
              <h2 className="text-base font-semibold">Attribution Declined — Needs Review (C11)</h2>
            </div>
            <DecisionSourceTag source="system_refused" />
          </div>
          <p className="text-sm text-ink">{detail.needs_review.what ?? "Evidence is insufficient to name one single cause safely."}</p>
          {detail.needs_review.missing && detail.needs_review.missing.length > 0 ? (
            <div>
              <p className="dp-caps mb-1 text-muted-2">Missing evidence or gaps</p>
              <ul className="list-disc pl-5 text-sm text-muted-foreground">
                {detail.needs_review.missing.map((m) => (
                  <li key={m}>{m}</li>
                ))}
              </ul>
            </div>
          ) : null}
          {detail.manual_review_options && detail.manual_review_options.length > 0 ? (
            <div className="flex flex-wrap gap-2">
              {detail.manual_review_options.map((opt) => (
                <span key={opt} className="rounded border border-line bg-surface-2 px-2 py-1 font-mono text-xs">
                  {opt}
                </span>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}

      {/* C3 Winner attribution summary + Role-aware Human decision controls */}
      {attr ? (
        <section aria-label="Winning attribution" className="dp-card dp-card--human space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="dp-caps text-muted-2">Primary attributed object (C3)</p>
              <h2 className="mt-1 font-mono text-lg font-semibold text-ink">
                {attr.object_kind}/{attr.object_name}
              </h2>
              <p className="mt-1 text-sm text-muted-foreground">
                Mechanism: <code className="font-mono text-ink">{attr.mechanism}</code> · Intent:{" "}
                <code className="font-mono text-ink">{attr.intent}</code>
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <DecisionSourceTag source={decisionSource} />
              <EvidenceLabel kind={decisionSource === "ai_proposed" ? "proposed" : "measured"} />
            </div>
          </div>

          {attr.fields && attr.fields.length > 0 ? (
            <div className="dp-diff">
              {attr.fields.map((f) => (
                <div key={f.field} className="break-all">
                  <span className="k">{f.field}: </span>
                  <span className="del">{String(f.previous_value ?? "unset")}</span>
                  <span className="k"> → </span>
                  <span className="add">{String(f.current_value ?? "unset")}</span>
                </div>
              ))}
            </div>
          ) : null}

          {detail.authorship_reading ? (
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
              <KitIcon name="dp-commit" size={16} />
              <span className="font-mono">{detail.authorship_reading}</span>
              {attr.change_event?.committed_at ? <BstTime iso={attr.change_event.committed_at} /> : null}
            </div>
          ) : null}

          <div className="flex flex-wrap items-center gap-1.5">
            <span className="dp-caps mr-1 text-muted-2">Support tally:</span>
            <span className="font-mono text-xs font-semibold text-ink">{attr.support_text}</span>
            <EvidenceLabel kind="measured" />
            {(attr.evidence_ids ?? []).map((eid) => (
              <EvidenceChip key={eid} evidence={makeEvidenceRef(eid, attr.support_text)} />
            ))}
          </div>

          {/* Human confirm / correct / decline controls (role-gated) */}
          <div className="border-t border-line pt-3 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={!canAct || isSample || decisionMutation.isPending}
                onClick={() => decisionMutation.mutate({ decision: "confirm", rationale: "confirmed by owner" })}
                className="dp-btn min-h-11 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <KitIcon name="dp-approve" size={16} />
                Confirm attribution
              </button>
              <button
                type="button"
                disabled={!canAct || isSample}
                onClick={() => {
                  setCorrectObjKind(attr.object_kind)
                  setCorrectObjName(attr.object_name)
                  setCorrectMechanism(attr.mechanism)
                  setCorrectField((attr.fields ?? [])[0]?.field ?? "")
                  setShowCorrectForm((v) => !v)
                }}
                className="dp-btn dp-btn--ghost min-h-11 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <KitIcon name="dp-edit" size={16} />
                Correct & teach pattern
              </button>
              <button
                type="button"
                disabled={!canAct || isSample || decisionMutation.isPending}
                onClick={() =>
                  decisionMutation.mutate({
                    decision: "decline",
                    rationale: rationale.trim() || "insufficient confidence to confirm attribution",
                  })
                }
                className="dp-btn dp-btn--ghost min-h-11 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <KitIcon name="dp-refused" size={16} />
                Decline
              </button>
              {!canAct ? (
                <span className="text-xs text-muted-foreground">
                  Requires <code>service-owner</code> or <code>platform-engineer</code> role (current: <code>{role}</code>).
                </span>
              ) : isSample ? (
                <span className="text-xs text-muted-foreground">Live backend incident required to persist decisions.</span>
              ) : null}
            </div>

            {showCorrectForm ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  decisionMutation.mutate({
                    decision: "correct",
                    object_kind: correctObjKind,
                    object_name: correctObjName,
                    mechanism: correctMechanism,
                    field: correctField || undefined,
                    rationale,
                  })
                }}
                className="grid gap-3 rounded border border-line bg-surface-2 p-3 sm:grid-cols-2"
              >
                <label className="grid gap-1 text-xs">
                  <span className="font-medium">Object kind</span>
                  <input
                    value={correctObjKind}
                    onChange={(e) => setCorrectObjKind(e.target.value)}
                    className="min-h-11 rounded border border-line bg-surface px-2.5 font-mono text-xs"
                  />
                </label>
                <label className="grid gap-1 text-xs">
                  <span className="font-medium">Object name</span>
                  <input
                    value={correctObjName}
                    onChange={(e) => setCorrectObjName(e.target.value)}
                    className="min-h-11 rounded border border-line bg-surface px-2.5 font-mono text-xs"
                  />
                </label>
                <label className="grid gap-1 text-xs">
                  <span className="font-medium">Mechanism</span>
                  <input
                    value={correctMechanism}
                    onChange={(e) => setCorrectMechanism(e.target.value)}
                    className="min-h-11 rounded border border-line bg-surface px-2.5 font-mono text-xs"
                  />
                </label>
                <label className="grid gap-1 text-xs">
                  <span className="font-medium">Field</span>
                  <input
                    value={correctField}
                    onChange={(e) => setCorrectField(e.target.value)}
                    className="min-h-11 rounded border border-line bg-surface px-2.5 font-mono text-xs"
                  />
                </label>
                <label className="grid gap-1 text-xs sm:col-span-2">
                  <span className="font-medium">Rationale (required — stored permanently as a reusable Correction)</span>
                  <input
                    required
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    placeholder="Why should future matching signatures prefer this target?"
                    className="min-h-11 rounded border border-line bg-surface px-2.5 text-xs"
                  />
                </label>
                <div className="flex flex-wrap gap-2 sm:col-span-2">
                  <button type="submit" disabled={decisionMutation.isPending} className="dp-btn min-h-11">
                    Save correction
                  </button>
                  <button
                    type="button"
                    onClick={() => setShowCorrectForm(false)}
                    className="dp-btn dp-btn--ghost min-h-11"
                  >
                    Cancel
                  </button>
                </div>
              </form>
            ) : null}

            {actionError ? <p className="text-xs text-sev-1">{actionError}</p> : null}
            {actionFeedback ? <p className="text-xs text-brand">{actionFeedback}</p> : null}
          </div>
        </section>
      ) : null}

      {/* Hypothesis Court Matrix (.dp-court) */}
      <section aria-label="Hypothesis Court matrix" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="dp-card__title flex items-center gap-2">
              <KitIcon name="dp-court" size={20} />
              Hypothesis Court Matrix
            </h2>
            <p className="text-xs text-muted-foreground">
              Every candidate change or telemetry hypothesis is scored by observed vs contradicted vs unavailable signals.
            </p>
          </div>
          <EvidenceLabel kind="measured" />
        </div>

        {isLoading && court.length === 0 ? (
          <p className="text-sm text-muted-foreground">Loading Hypothesis Court…</p>
        ) : court.length === 0 ? (
          <EmptyState
            title="No court hypotheses recorded yet"
            next="Run attribution or wait for the pipeline to judge candidate mechanisms."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="dp-court">
              <thead>
                <tr>
                  <th>Hypothesis</th>
                  {Array.from({ length: maxSignals }, (_, idx) => (
                    <th key={idx} title={`Signal check ${idx + 1}`}>S{idx + 1}</th>
                  ))}
                  <th>Tally</th>
                  <th>Verdict</th>
                </tr>
              </thead>
              <tbody>
                {court.map((entry) => {
                  const vLower = entry.verdict.toLowerCase()
                  const isSelected = activeEntry?.hypothesis.id === entry.hypothesis.id
                  return (
                    <tr
                      key={entry.hypothesis.id}
                      data-v={vLower}
                      onClick={() => useStore.setState({ selectedHypothesisId: entry.hypothesis.id })}
                      className={cn(
                        "cursor-pointer transition-colors hover:bg-surface-2",
                        isSelected && "bg-surface-2",
                      )}
                    >
                      <td>
                        <div className="dp-hyp">
                          <span className="flex flex-wrap items-center gap-1.5">
                            <span className="font-mono text-xs font-semibold text-ink">{entry.hypothesis.id}</span>
                            <code>{entry.hypothesis.object_kind}/{entry.hypothesis.object_name}</code>
                            <span className="text-xs text-muted-foreground">({entry.hypothesis.mechanism})</span>
                          </span>
                          <small>{entry.hypothesis.claim}</small>
                        </div>
                      </td>
                      {Array.from({ length: maxSignals }, (_, idx) => {
                        const chk = entry.checks[idx]
                        if (!chk) {
                          return (
                            <td key={idx}>
                              <span className="dp-cell" data-c="na" aria-label="Not applicable">—</span>
                            </td>
                          )
                        }
                        const icon =
                          chk.verdict === "observed"
                            ? "dp-supported"
                            : chk.verdict === "contradicted"
                              ? "dp-ruled-out"
                              : "dp-insufficient"
                        return (
                          <td key={idx} title={`${chk.signal}: ${chk.verdict}${chk.observed_value !== null && chk.observed_value !== undefined ? ` (${String(chk.observed_value)})` : ""}`}>
                            <span className="dp-cell" data-c={chk.verdict}>
                              <KitIcon name={icon} size={16} />
                            </span>
                          </td>
                        )
                      })}
                      <td>
                        <span className="dp-tally">
                          {entry.observed_count}/{entry.total_count}
                        </span>
                      </td>
                      <td>
                        <span className="dp-verdict" data-v={vLower}>
                          {entry.verdict}
                        </span>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Selected hypothesis signal details */}
        {activeEntry ? (
          <div className="rounded border border-line bg-surface-2 p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-xs font-semibold">
                {activeEntry.hypothesis.id}: {activeEntry.hypothesis.object_kind}/{activeEntry.hypothesis.object_name} — Signal Checks
              </p>
              <DecisionSourceTag source={sourceOf(activeEntry.hypothesis.proposed_by) ?? "rule_decided"} />
            </div>
            <ul className="space-y-1.5 text-xs">
              {activeEntry.checks.map((chk, idx) => (
                <li
                  key={`${chk.signal}-${idx}`}
                  data-evidence-id={chk.evidence_id ?? undefined}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-line bg-surface px-2.5 py-1.5"
                >
                  <div className="min-w-0">
                    <span className="font-medium text-ink">{chk.signal}</span>
                    <span className="ml-2 text-muted-foreground">expected: {chk.expected}</span>
                    {chk.observed_value !== null && chk.observed_value !== undefined ? (
                      <span className="ml-2 font-mono text-ink">observed: {String(chk.observed_value)}</span>
                    ) : null}
                  </div>
                  <div className="flex items-center gap-2">
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.5 font-mono text-[11px] uppercase",
                        chk.verdict === "observed" && "bg-surface-2 text-brand",
                        chk.verdict === "contradicted" && "bg-sev-1-bg text-sev-1",
                        chk.verdict === "unavailable" && "pattern-A11 text-muted-foreground",
                      )}
                    >
                      {chk.verdict}
                    </span>
                    {chk.evidence_id ? (
                      <EvidenceChip evidence={makeEvidenceRef(chk.evidence_id, chk.signal)} />
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </section>

      {/* Narrative (5 lines with inline clickable EvidenceChips) & Ruled-Out (C5) */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section aria-label="Verified narrative" className="dp-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="dp-card__title">Five-Line Summary</h2>
            <EvidenceLabel kind="measured" />
          </div>
          {detail.narrative && detail.narrative.length > 0 ? (
            <ol className="space-y-2 text-sm">
              {detail.narrative.map((line, i) => {
                const isUnknown = line.toLowerCase().startsWith("unknown")
                return (
                  <li
                    key={i}
                    className={cn(
                      "rounded border border-line px-3 py-2 leading-relaxed",
                      isUnknown ? "border-dashed bg-surface-2 text-muted-foreground" : "bg-surface",
                    )}
                  >
                    <span className="mr-2 font-mono text-xs text-muted-2">{i + 1}.</span>
                    {splitNarrativeEvidence(line).map((part, pIdx) =>
                      part.type === "id" ? (
                        <EvidenceChip key={pIdx} evidence={makeEvidenceRef(part.value, line)} className="mx-1" />
                      ) : (
                        <span key={pIdx}>{part.value}</span>
                      ),
                    )}
                  </li>
                )
              })}
            </ol>
          ) : (
            <p className="text-sm text-muted-foreground">No narrative lines recorded yet.</p>
          )}
        </section>

        <section aria-label="Ruled-out causes and sources searched" className="dp-card space-y-4">
          <h2 className="dp-card__title">Ruled-Out Causes (C5) & Sources</h2>
          {attr?.ruled_out && attr.ruled_out.length > 0 ? (
            <ul className="space-y-2 text-sm">
              {attr.ruled_out.map((ro, i) => (
                <li key={`${ro.what}-${i}`} className="rounded border border-line bg-surface-2 p-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-xs font-medium line-through decoration-sev-1">{ro.what}</span>
                    <span className="dp-verdict text-[10px]" data-v="ruled_out">RULED_OUT</span>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">{ro.why}</p>
                  {ro.evidence_ids && ro.evidence_ids.length > 0 ? (
                    <div className="mt-1.5 flex flex-wrap gap-1.5">
                      {ro.evidence_ids.map((eid) => (
                        <EvidenceChip key={eid} evidence={makeEvidenceRef(eid, ro.why)} />
                      ))}
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-muted-foreground">No ruled-out alternatives recorded.</p>
          )}

          <div className="space-y-2 border-t border-line pt-3">
            <p className="dp-caps text-muted-2">Change sources searched (4 required for clean exoneration)</p>
            <div className="flex flex-wrap gap-2">
              {(detail.sources_searched ?? []).map((src) => (
                <span key={src} className="dp-pill dp-pill--machine">{src}</span>
              ))}
            </div>
            {detail.discriminators && detail.discriminators.length > 0 ? (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {detail.discriminators.map((d) => (
                  <span key={d} className="rounded border border-line bg-surface-2 px-2 py-0.5 font-mono text-xs text-ink">
                    {d}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        </section>
      </div>

      {/* Response Flags x Reporter breakdown */}
      {detail.flags_table && detail.flags_table.length > 0 ? (
        <section aria-label="Response flags by reporter" className="dp-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="dp-card__title">Envoy Response Flags × Reporter</h2>
            <EvidenceLabel kind="measured" />
          </div>
          <div className="overflow-x-auto">
            <table className="dp-ex">
              <thead>
                <tr>
                  <th>Reporter</th>
                  <th>Flags</th>
                  <th>HTTP Status</th>
                  <th>Upstream</th>
                  <th className="text-right">Count</th>
                </tr>
              </thead>
              <tbody>
                {detail.flags_table.map((row, idx) => (
                  <tr key={`${row.reporter}-${row.response_flags}-${row.status_code}-${idx}`}>
                    <td className="font-mono">{row.reporter}</td>
                    <td className="font-mono font-semibold text-ink">{row.response_flags}</td>
                    <td className="font-mono">{row.status_code}</td>
                    <td className="font-mono text-muted-foreground">{row.upstream ?? "—"}</td>
                    <td className="text-right font-mono">{row.count.toLocaleString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  )
}

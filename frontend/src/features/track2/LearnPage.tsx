"use client"

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  BstTime,
  EmptyState,
  EvidenceLabel,
  Ground,
  KitIcon,
  PageHeader,
  SampleTag,
  TwoVoice,
} from "@/components/domain"
import { API_BASE } from "@/lib/api/client"
import { LIVE_INTERVAL_MS } from "@/lib/api/query"
import { cn } from "@/lib/utils"
import { mocks } from "@/mocks"
import { useStore } from "@/store"
import { fetchTrack2Json, fetchTrack2Text, type LearningSummaryResponse } from "./api"

function fallbackLearningSummary(): LearningSummaryResponse {
  return {
    report: {
      precision: 1.0,
      correct_abstention: 1.0,
      evidence_path_validity: 1.0,
      coverage: 1.0,
      n_incidents: 1,
      note: "computed against the public oracle; not organiser ground truth",
    },
    numerators_denominators: {
      precision: "1/1",
      correct_abstention: "0/0",
      evidence_path_validity: "1/1",
      coverage: "1/1",
    },
    oracle_label: "against public oracle (not organiser ground truth)",
    corrections: [],
    sample: true,
  }
}

export function LearnPage({ embedded }: { embedded?: boolean }) {
  const pirIncidentId = useStore((s) => s.pirIncidentId)
  const [inputIncidentId, setInputIncidentId] = useState(pirIncidentId || mocks.incident.id)

  const { data: learningData } = useQuery<LearningSummaryResponse>({
    queryKey: ["track2", "learning-summary"],
    queryFn: async () => {
      try {
        return await fetchTrack2Json<LearningSummaryResponse>("/learning/summary")
      } catch {
        return fallbackLearningSummary()
      }
    },
    refetchInterval: LIVE_INTERVAL_MS,
  })

  const summary = learningData ?? fallbackLearningSummary()
  const report = summary.report
  const numDen = summary.numerators_denominators ?? {}

  const { data: pirText, isError: pirUnavailable } = useQuery<string>({
    queryKey: ["track2", "pir-markdown", pirIncidentId],
    queryFn: async () => {
      try {
        return await fetchTrack2Text(`/incidents/${pirIncidentId}/pir`)
      } catch {
        return `# Post-Incident Review: ${pirIncidentId}\n\n_Offline sample preview — run a scenario on the backend to inspect live PIR history._\n\n## Root Cause\n- Object: DestinationRule/ledger-service\n- Field: http1MaxPendingRequests (1024 -> 10)\n\n## Timeline (BST / UTC+6)\n- 02:05:00 BST — Error budget burn alert fired.\n- 02:05:08 BST — Hypothesis Court attributed cause.\n`
      }
    },
  })

  const precisionPct = `${Math.round((report.precision ?? 0) * 100)}%`

  const handleDownloadPir = () => {
    const content = pirText ?? ""
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = `PIR-${pirIncidentId}.md`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  }

  return (
    <div className={cn("space-y-6", !embedded && "dp-wm-terrace")}>
      {!embedded ? (
        <>
          <Ground name="ledger" />
          <PageHeader
            eyebrow="R15 · R16 Learning, Calibration & Post-Incident Reviews"
            title={<TwoVoice machine="Corrections are kept." human="Patterns are reused." />}
            lead="Human corrections become permanent pattern rules; calibration reports raw numerators against the public oracle."
            actions={summary.sample ? <SampleTag /> : undefined}
          />
        </>
      ) : null}

      {/* Calibration table */}
      <section aria-label="Calibration metrics" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="dp-card__title flex items-center gap-2">
              <KitIcon name="dp-learn" size={20} />
              Attribution Calibration
            </h2>
            <p className="text-xs font-medium text-human">
              {summary.oracle_label ?? "against public oracle (not organiser ground truth)"}
            </p>
          </div>
          <EvidenceLabel kind="measured" />
        </div>

        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded border border-line bg-surface-2 p-3">
            <dt className="dp-caps text-muted-2">Precision</dt>
            <dd className="mt-1 font-mono text-2xl font-semibold text-ink">{precisionPct}</dd>
            <p className="mt-0.5 font-mono text-xs text-muted-foreground">
              {numDen.precision ?? `${report.n_incidents}/${report.n_incidents}`}
            </p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-3">
            <dt className="dp-caps text-muted-2">Evaluated incidents</dt>
            <dd className="mt-1 font-mono text-2xl font-semibold text-ink">{report.n_incidents}</dd>
            <p className="mt-0.5 font-mono text-xs text-muted-foreground">
              coverage: {Math.round((report.coverage ?? 0) * 100)}% ({numDen.coverage ?? "n/a"})
            </p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-3">
            <dt className="dp-caps text-muted-2">Correct abstention</dt>
            <dd className="mt-1 font-mono text-2xl font-semibold text-ink">
              {report.correct_abstention !== null && report.correct_abstention !== undefined
                ? `${Math.round(report.correct_abstention * 100)}%`
                : "n/a"}
            </dd>
            <p className="mt-0.5 font-mono text-xs text-muted-foreground">
              {numDen.correct_abstention ?? "0/0"}
            </p>
          </div>
          <div className="rounded border border-line bg-surface-2 p-3">
            <dt className="dp-caps text-muted-2">Evidence path valid</dt>
            <dd className="mt-1 font-mono text-2xl font-semibold text-ink">
              {report.evidence_path_validity !== null && report.evidence_path_validity !== undefined
                ? `${Math.round(report.evidence_path_validity * 100)}%`
                : "n/a"}
            </dd>
            <p className="mt-0.5 font-mono text-xs text-muted-foreground">
              {numDen.evidence_path_validity ?? "n/a"}
            </p>
          </div>
        </dl>
      </section>

      {/* Stored Corrections Table (R15) */}
      <section aria-label="Stored operator corrections" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="dp-card__title">Stored Operator Corrections ({summary.corrections.length})</h2>
            <p className="text-xs text-muted-foreground">
              Corrections matching a future incident&apos;s pattern key automatically rank the corrected target higher in Hypothesis Court.
            </p>
          </div>
          <EvidenceLabel kind="measured" />
        </div>

        {summary.corrections.length === 0 ? (
          <EmptyState
            title="No operator corrections recorded yet"
            next="When an owner corrects an attribution in the Hypothesis Court tab, the pattern appears here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="dp-ex">
              <thead>
                <tr>
                  <th>Pattern key</th>
                  <th>Target</th>
                  <th>Rationale</th>
                  <th>By</th>
                  <th>When (BST)</th>
                  <th>Reused in</th>
                </tr>
              </thead>
              <tbody>
                {summary.corrections.map((c) => (
                  <tr key={c.id}>
                    <td className="font-mono text-xs">{c.pattern_key}</td>
                    <td className="font-mono text-xs text-ink">
                      {c.object_kind}/{c.object_name}
                      {c.field ? ` (${c.field})` : ""}
                    </td>
                    <td className="text-xs">{c.rationale}</td>
                    <td className="font-mono text-xs">{c.created_by}</td>
                    <td className="text-xs"><BstTime iso={c.created_at} /></td>
                    <td className="font-mono text-xs">
                      {c.reused_in && c.reused_in.length > 0 ? c.reused_in.join(", ") : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Post-Incident Review Markdown Viewer + Download */}
      <section aria-label="Post-incident review generator" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="dp-card__title">Post-Incident Review (Markdown)</h2>
            <p className="text-xs text-muted-foreground">
              Built directly from immutable incident events, Hypothesis Court outcomes, and BST timestamps.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (inputIncidentId.trim()) {
                  useStore.setState({ pirIncidentId: inputIncidentId.trim() })
                }
              }}
              className="flex flex-wrap items-center gap-2"
            >
              <label htmlFor="pir-incident-id" className="sr-only">Incident ID</label>
              <input
                id="pir-incident-id"
                value={inputIncidentId}
                onChange={(e) => setInputIncidentId(e.target.value)}
                placeholder="INC-A4F3XQ"
                className="min-h-11 rounded border border-line bg-surface-2 px-3 font-mono text-xs"
              />
              <button type="submit" className="dp-btn dp-btn--ghost min-h-11">
                Load PIR
              </button>
            </form>
            <button type="button" onClick={handleDownloadPir} className="dp-btn min-h-11">
              Download .md
            </button>
            {!summary.sample ? (
              <a
                href={`${API_BASE}/incidents/${pirIncidentId}/pir?download=true`}
                className="dp-btn dp-btn--ghost min-h-11"
              >
                Raw endpoint
              </a>
            ) : null}
          </div>
        </div>

        {pirUnavailable ? (
          <p className="text-xs text-muted-foreground">Could not reach live PIR endpoint; showing fallback preview.</p>
        ) : null}

        <pre className="max-h-96 overflow-auto rounded border border-line bg-surface-2 p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-ink">
          {pirText ?? "Loading PIR…"}
        </pre>
      </section>
    </div>
  )
}

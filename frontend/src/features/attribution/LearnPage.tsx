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
  Sprite,
  TwoVoice,
} from "@/components/domain"
import { API_BASE } from "@/lib/api/client"
import { LIVE_INTERVAL_MS } from "@/lib/api/query"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import { fetchTrack2Json, fetchTrack2Text, type LearningSummaryResponse } from "./api"

export function LearnPage({ embedded }: { embedded?: boolean }) {
  const pirIncidentId = useStore((s) => s.pirIncidentId)
  const [inputIncidentId, setInputIncidentId] = useState(pirIncidentId || "")

  const { data: summary, isLoading: learningLoading, isError: learningError } = useQuery<LearningSummaryResponse>({
    queryKey: ["track2", "learning-summary"],
    queryFn: () => fetchTrack2Json<LearningSummaryResponse>("/learning/summary"),
    refetchInterval: LIVE_INTERVAL_MS,
    retry: false,
  })

  const { data: pirText, isError: pirUnavailable } = useQuery<string>({
    queryKey: ["track2", "pir-markdown", pirIncidentId],
    queryFn: () => fetchTrack2Text(`/incidents/${pirIncidentId}/pir`),
    enabled: Boolean(pirIncidentId),
    retry: false,
  })

  const headerBlock = !embedded ? (
    <>
      <Ground name="ledger" />
      <PageHeader
        eyebrow="R15 · R16 Learning, Calibration & Post-Incident Reviews"
        title={<TwoVoice machine="Corrections are kept." human="Patterns are reused." />}
        lead="Human corrections become permanent pattern rules; calibration reports raw numerators against the public oracle."
      />
    </>
  ) : null

  if (learningLoading && !summary) {
    return (
      <div className={cn("space-y-6", !embedded && "m1-enter")}>
        {headerBlock}
        <div className="grid gap-4 md:grid-cols-2" role="status" aria-busy aria-label="Loading learning calibration">
          <div className="dp-skel h-44 rounded-lg" />
          <div className="dp-skel h-44 rounded-lg" />
        </div>
      </div>
    )
  }

  if (learningError || !summary) {
    return (
      <div className={cn("space-y-6", !embedded && "m1-enter")}>
        {headerBlock}
        <EmptyState
          illustration="A6"
          title="Calibration & learning summary unavailable"
          next="Start the backend API and replay incidents to inspect calibration scores and stored corrections."
        />
      </div>
    )
  }

  const report = summary.report
  const numDen = summary.numerators_denominators ?? {}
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
      {headerBlock}

      {/* Calibration table */}
      <section aria-label="Calibration metrics" className="dp-card dp-card--machine dp-steep-in space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <Sprite name="tally" size={24} play="once" />
            <div>
              <h2 className="dp-card__title flex items-center gap-2">
                <KitIcon name="dp-learn" size={20} />
                Attribution Calibration
              </h2>
            <p className="text-xs font-medium text-human">
              {summary.oracle_label ?? "against public oracle (not organiser ground truth)"}
            </p>
            </div>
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
      <section aria-label="Stored operator corrections" className="dp-card dp-card--human dp-pluck-in space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <Sprite name="pluck" size={22} play="once" />
            <div>
              <h2 className="dp-card__title">Stored Operator Corrections ({summary.corrections.length})</h2>
              <p className="text-xs text-muted-foreground">
                Corrections matching a future incident&apos;s pattern key automatically rank the corrected target higher in Hypothesis Court.
              </p>
            </div>
          </div>
          <EvidenceLabel kind="measured" />
        </div>

        {summary.corrections.length === 0 ? (
          <EmptyState
            illustration="A6"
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
                {(summary.corrections ?? []).map((c) => {
                  const objectKind = c.after?.object_kind ?? c.object_kind ?? "—"
                  const objectName = c.after?.object_name ?? c.object_name ?? "—"
                  const field = c.after?.field ?? c.field
                  const actor = c.created_by ?? c.actor ?? "—"
                  return (
                    <tr key={c.id}>
                      <td className="font-mono text-xs">{c.pattern_key}</td>
                      <td className="font-mono text-xs text-ink">
                        {objectKind}/{objectName}
                        {field ? ` (${field})` : ""}
                      </td>
                      <td className="text-xs">{c.rationale}</td>
                      <td className="font-mono text-xs">{actor}</td>
                      <td className="text-xs">{c.created_at ? <BstTime iso={c.created_at} /> : "—"}</td>
                      <td className="font-mono text-xs">
                        {c.reused_in && c.reused_in.length > 0 ? c.reused_in.join(", ") : "—"}
                      </td>
                    </tr>
                  )
                })}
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
            <button type="button" onClick={handleDownloadPir} disabled={!pirText} className="dp-btn min-h-11 disabled:opacity-40">
              Download .md
            </button>
            {pirIncidentId ? (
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
          <p className="text-xs text-sev-1">Could not reach live PIR endpoint for {pirIncidentId}.</p>
        ) : null}

        <pre className="max-h-96 overflow-auto rounded border border-line bg-surface-2 p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-ink">
          {pirIncidentId ? (pirText ?? "Loading PIR…") : "Enter an incident ID above (e.g. INC-...) and click Load PIR to inspect its Markdown report."}
        </pre>
      </section>
    </div>
  )
}

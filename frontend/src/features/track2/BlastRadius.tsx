"use client"

import { useParams } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import {
  DecisionSourceTag,
  EvidenceLabel,
  Ground,
  KitIcon,
  PageHeader,
  SampleTag,
  SeverityBadge,
  TwoVoice,
} from "@/components/domain"
import { LIVE_INTERVAL_MS } from "@/lib/api/query"
import { cn } from "@/lib/utils"
import { mocks } from "@/mocks"
import { useStore } from "@/store"
import type { AmpReadingMode } from "@/store/slices/track2"
import { fetchTrack2Json, type BlastDetailResponse } from "./api"

const EDGE_SERVICES = ["gateway-edge", "payments-api", "ledger-service", "kyc-service", "fx-rates-service"] as const
const OFF_PATH_SERVICES = ["settlement-service", "notification-service", "fx-rates-cache"] as const

function fallbackBlast(incidentId: string): BlastDetailResponse {
  const d = mocks.incidentDetail
  const br = d.blast_radius ?? {
    services: ["payments-api", "ledger-service"],
    routes: ["/v1/payments/charge"],
    merchants: [],
    user_visible_requests: 4260,
    user_visible_error_rate: 0.142,
    internal_error_rate: 0.142,
    amplification: 1.0,
    sample: true,
  }
  const sev = d.severity ?? {
    level: "SEV-1",
    reason: "user-visible error rate 14.2%",
    threshold: "> 5% of edge requests",
  }
  return {
    incident_id: incidentId,
    blast_radius: br,
    amplification: {
      part1: {
        factor: 2.0,
        edge_failures: br.user_visible_requests ?? 4260,
        upstream_attempts: (br.user_visible_requests ?? 4260) * 2,
        explanation: "Part I naive reading: raw edge-to-upstream attempt count before baseline deduplication.",
      },
      corrected: {
        factor: br.amplification ?? 1.0,
        edge_failures: br.user_visible_requests ?? 4260,
        upstream_attempts: br.user_visible_requests ?? 4260,
        explanation: "Corrected §17 reading: unique client requests after excluding baseline retries.",
      },
      note: "Both readings retained so responders see why Part I differed from corrected telemetry.",
    },
    severity: (sev.level as BlastDetailResponse["severity"]) ?? "SEV-1",
    severity_reason: sev.reason,
    threshold: sev.threshold ?? "> 5% user-visible error rate or >= 14.4x Tier 1 burn",
    sample: true,
  }
}

export function BlastRadius({ embedded }: { embedded?: boolean }) {
  const params = useParams<{ id?: string }>()
  const incidentId = params?.id ?? mocks.incident.id
  const ampMode = useStore((s) => s.ampReadingMode)

  const { data } = useQuery<BlastDetailResponse>({
    queryKey: ["track2", "blast-detail", incidentId],
    queryFn: async () => {
      try {
        return await fetchTrack2Json<BlastDetailResponse>(`/incidents/${incidentId}/blast-radius/detail`)
      } catch {
        return fallbackBlast(incidentId)
      }
    },
    refetchInterval: LIVE_INTERVAL_MS,
  })

  const detail = data ?? fallbackBlast(incidentId)
  const br = detail.blast_radius
  const affected = new Set(br.services ?? [])
  const userPct = ((br.user_visible_error_rate ?? 0) * 100).toFixed(2)
  const internalPct = ((br.internal_error_rate ?? 0) * 100).toFixed(2)
  const amp = detail.amplification

  return (
    <div className={cn("space-y-6", !embedded && "dp-wm-terrace")}>
      {!embedded ? (
        <>
          <Ground name="keyline" />
          <PageHeader
            eyebrow={`S5 Blast Radius & Severity · ${incidentId}`}
            title={<TwoVoice machine="See who is hurt." human="Decide how loud." />}
            lead="Edge-path services separated from off-path background services, with internal vs user-visible impact."
            actions={detail.sample ? <SampleTag /> : undefined}
          />
        </>
      ) : detail.sample ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <SampleTag />
          <span>Showing bundled sample blast-radius topology for {incidentId}.</span>
        </div>
      ) : null}

      {/* Explainable Severity Strategy Card */}
      <section aria-label="Explainable severity decision" className="dp-card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="dp-card__title">Severity Classification</h2>
          <div className="flex flex-wrap items-center gap-2">
            <DecisionSourceTag source="rule_decided" />
            <SeverityBadge
              level={detail.severity}
              reason={detail.severity_reason || "Evaluated against error-rate and burn-rate policy"}
              threshold={detail.threshold}
            />
          </div>
        </div>
        <p className="text-sm text-ink">{detail.severity_reason}</p>
        {detail.threshold ? (
          <p className="font-mono text-xs text-muted-foreground">Threshold rule: {detail.threshold}</p>
        ) : null}
      </section>

      {/* Edge-path vs Off-path Topology Map (tokens only, no raw hex) */}
      <section aria-label="Edge path versus off-path topology" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="dp-card__title">Service Path Topology</h2>
            <p className="text-xs text-muted-foreground">
              Only services on the edge request path contribute to user-visible error rates. Off-path batch & cache nodes are isolated.
            </p>
          </div>
          <EvidenceLabel kind="measured" />
        </div>

        <div className="grid gap-4 lg:grid-cols-3">
          {/* On Edge Request Path SVG */}
          <div className="lg:col-span-2 rounded-md border border-line bg-surface-2 p-3 overflow-x-auto">
            <p className="dp-caps mb-2 text-muted-2">Edge request path</p>
            <svg
              viewBox="0 0 640 210"
              role="img"
              aria-label="Edge request path topology from gateway-edge to payments-api and backend dependencies"
              className="w-full min-w-[460px] h-auto"
            >
              {/* Connectors */}
              <line x1="145" y1="105" x2="225" y2="105" stroke="var(--dp-line-strong)" strokeWidth="2" />
              <line x1="365" y1="105" x2="445" y2="42" stroke="var(--dp-line-strong)" strokeWidth="2" />
              <line x1="365" y1="105" x2="445" y2="105" stroke="var(--dp-line-strong)" strokeWidth="2" />
              <line x1="365" y1="105" x2="445" y2="168" stroke="var(--dp-line-strong)" strokeWidth="2" />

              {[
                { name: "gateway-edge", x: 15, y: 80, w: 130 },
                { name: "payments-api", x: 225, y: 80, w: 140 },
                { name: "ledger-service", x: 445, y: 18, w: 175 },
                { name: "kyc-service", x: 445, y: 80, w: 175 },
                { name: "fx-rates-service", x: 445, y: 142, w: 175 },
              ].map((node) => {
                const hit = affected.has(node.name)
                return (
                  <g key={node.name} transform={`translate(${node.x}, ${node.y})`}>
                    <rect
                      width={node.w}
                      height={50}
                      rx={6}
                      fill={hit ? "var(--sev-1-bg)" : "var(--dp-panel)"}
                      stroke={hit ? "var(--sev-1)" : "var(--dp-line-strong)"}
                      strokeWidth={hit ? 2 : 1.2}
                    />
                    <text
                      x={node.w / 2}
                      y={22}
                      textAnchor="middle"
                      fill={hit ? "var(--sev-1)" : "var(--dp-text)"}
                      fontSize="12"
                      fontFamily="var(--dp-font-data)"
                      fontWeight={hit ? "700" : "500"}
                    >
                      {node.name}
                    </text>
                    <text
                      x={node.w / 2}
                      y={39}
                      textAnchor="middle"
                      fill="var(--dp-text-3)"
                      fontSize="10"
                      fontFamily="var(--dp-font-data)"
                    >
                      {hit ? "IMPACTED (EDGE)" : "healthy"}
                    </text>
                  </g>
                )
              })}
            </svg>
          </div>

          {/* Visibly separated Off-Path Box */}
          <div className="rounded-md border-2 border-dashed border-line-strong bg-inset p-3 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <p className="dp-caps text-muted-2">Off-path services</p>
              <KitIcon name="dp-exclude" size={16} />
            </div>
            <p className="text-xs text-muted-foreground">
              Async or side-cache nodes excluded from edge blast radius unless directly implicated.
            </p>
            <ul className="space-y-2">
              {OFF_PATH_SERVICES.map((svc) => {
                const hit = affected.has(svc)
                return (
                  <li
                    key={svc}
                    className={cn(
                      "flex items-center justify-between rounded border px-2.5 py-2 font-mono text-xs",
                      hit ? "border-sev-2 bg-sev-2-bg text-ink" : "border-line bg-surface text-muted-foreground",
                    )}
                  >
                    <span>{svc}</span>
                    <span>{hit ? "flagged" : "excluded"}</span>
                  </li>
                )
              })}
            </ul>
            <p className="text-[11px] text-muted-foreground">
              Edge nodes tracked: {EDGE_SERVICES.length} · Off-path nodes: {OFF_PATH_SERVICES.length}
            </p>
          </div>
        </div>
      </section>

      {/* C6 Internal vs User-Visible Split + Amplification Readings */}
      <div className="grid gap-4 lg:grid-cols-2">
        <section aria-label="Internal versus user-visible impact" className="dp-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="dp-card__title">User-Visible vs Internal Impact (C6)</h2>
            <EvidenceLabel kind="measured" />
          </div>
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="rounded border border-line bg-surface-2 p-3">
              <dt className="dp-caps text-muted-2">User-visible err</dt>
              <dd className="mt-1 font-mono text-2xl font-semibold text-sev-1">{userPct}%</dd>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3">
              <dt className="dp-caps text-muted-2">Internal err</dt>
              <dd className="mt-1 font-mono text-2xl font-semibold text-ink">{internalPct}%</dd>
            </div>
            <div className="rounded border border-line bg-surface-2 p-3">
              <dt className="dp-caps text-muted-2">Impacted edge reqs</dt>
              <dd className="mt-1 font-mono text-2xl font-semibold text-ink">
                {(br.user_visible_requests ?? 0).toLocaleString()}
              </dd>
            </div>
          </dl>

          <div className="space-y-2 text-xs">
            <div>
              <span className="dp-caps text-muted-2">Affected routes: </span>
              {br.routes && br.routes.length > 0 ? (
                <span className="inline-flex flex-wrap gap-1.5">
                  {br.routes.map((r) => (
                    <code key={r} className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono">{r}</code>
                  ))}
                </span>
              ) : (
                <span className="text-muted-foreground">none isolated</span>
              )}
            </div>
            <div>
              <span className="dp-caps text-muted-2">Affected merchants: </span>
              {br.merchants && br.merchants.length > 0 ? (
                <span className="inline-flex flex-wrap gap-1.5">
                  {br.merchants.map((m) => (
                    <code key={m} className="rounded border border-line bg-surface-2 px-1.5 py-0.5 font-mono">{m}</code>
                  ))}
                </span>
              ) : (
                <span className="text-muted-foreground">system-wide / unspecified</span>
              )}
            </div>
          </div>
        </section>

        <section aria-label="Retry amplification comparison" className="dp-card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="dp-card__title">Retry Amplification (Part I vs Corrected §17)</h2>
            <div className="flex flex-wrap gap-1" role="group" aria-label="Amplification reading mode">
              {(["both", "part1", "corrected"] as AmpReadingMode[]).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => useStore.setState({ ampReadingMode: mode })}
                  className={cn(
                    "min-h-11 rounded border px-2.5 py-1 font-mono text-xs capitalize",
                    ampMode === mode
                      ? "border-human bg-surface-2 text-ink font-semibold"
                      : "border-line bg-transparent text-muted-foreground",
                  )}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {(ampMode === "both" || ampMode === "part1") ? (
              <div className="rounded border border-dashed border-line-strong bg-surface-2 p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="dp-caps text-muted-2">Part I reading</span>
                  <EvidenceLabel kind="measured" />
                </div>
                <p className="font-mono text-2xl font-semibold text-ink">
                  {(amp?.part1?.factor ?? br.amplification ?? 1).toFixed(2)}x
                </p>
                <p className="text-xs text-muted-foreground">
                  {amp?.part1?.explanation ?? "Raw upstream attempt multiplier prior to deduplication."}
                </p>
              </div>
            ) : null}

            {(ampMode === "both" || ampMode === "corrected") ? (
              <div className="rounded border border-brand/50 bg-surface-2 p-3 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="dp-caps text-brand">Corrected reading</span>
                  <EvidenceLabel kind="measured" />
                </div>
                <p className="font-mono text-2xl font-semibold text-ink">
                  {(amp?.corrected?.factor ?? br.amplification ?? 1).toFixed(2)}x
                </p>
                <p className="text-xs text-muted-foreground">
                  {amp?.corrected?.explanation ?? "Adjusted amplification after baseline & proxy deduplication."}
                </p>
              </div>
            ) : null}
          </div>
          {amp?.note ? <p className="text-xs text-muted-foreground">{amp.note}</p> : null}
        </section>
      </div>
    </div>
  )
}

"use client"

import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { Suspense } from "react"
import { BstTime } from "@/components/domain/BstTime"
import { DecisionSourceTag, sourceOf } from "@/components/domain/DecisionSourceTag"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { KitIcon } from "@/components/domain/KitIcon"
import { PageHeader } from "@/components/domain/PageHeader"
import { StateChip, type IncidentState } from "@/components/domain/StateChip"
import { SeverityBadge } from "@/components/domain/SeverityBadge"
import { Sprite } from "@/components/domain/Sprite"
import { TwoVoice } from "@/components/domain/Voice"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, unwrap } from "@/lib/api/client"
import type { IconName } from "@/lib/icon-names"
import { cn } from "@/lib/utils"
import { SliPanel } from "../observability/SliPanel"
import { BlastRadius } from "../attribution/BlastRadius"
import { CourtBoard } from "../attribution/CourtBoard"
import { TrajectoryReplay } from "../attribution/TrajectoryReplay"
import { AuditHistory } from "../remediation/AuditHistory"
import { PlanSafety } from "../remediation/PlanSafety"
import { useLive } from "./useLive"

const TABS = [
  { key: "sli", label: "SLI and burn" },
  { key: "attribution", label: "Attribution" },
  { key: "blast", label: "Blast radius" },
  { key: "plan", label: "Plan and safety" },
  { key: "history", label: "History" },
] as const

/** The eight stages of the chain. Duotone glyphs: machine green, human amber. */
const STAGES: { key: string; label: string; glyph: IconName }[] = [
  { key: "collect", label: "Collect", glyph: "dg-collect" }, { key: "observe", label: "Observe", glyph: "dg-observe" },
  { key: "correlate", label: "Correlate", glyph: "dg-correlate" }, { key: "attribute", label: "Attribute", glyph: "dg-attribute" },
  { key: "decide", label: "Decide", glyph: "dg-decide" }, { key: "remediate", label: "Remediate", glyph: "dg-remediate" },
  { key: "verify", label: "Verify", glyph: "dg-verify" }, { key: "learn", label: "Learn", glyph: "dg-learn" },
]

/** Where each incident state sits on the chain. The server owns the transition; this only draws it. */
const STEP: Record<string, number> = {
  DETECTED: 0, ATTRIBUTING: 2, ATTRIBUTED: 3, NEEDS_REVIEW: 3, PLANNING: 4,
  AWAITING_APPROVAL: 4, EXECUTING: 5, VERIFYING: 6, RESOLVED: 7, ESCALATED: 7,
}
const HUMAN_ROLES = new Set(["sre-oncall", "platform-engineer", "service-owner", "eng-manager"])

function Stepper({ done, stopped }: { done: number; stopped: string | null }) {
  return (
    <ol className="grid grid-cols-4 gap-2 sm:grid-cols-8" aria-label="Pipeline stages">
      {STAGES.map((s, i) => {
        const state = stopped === s.key ? "stopped" : i < done ? "done" : i === done ? "current" : "pending"
        return (
          <li key={s.key} aria-current={state === "current" ? "step" : undefined} data-outcome={state}
            className={cn("flex min-h-16 min-w-0 flex-col items-center justify-center gap-1 rounded-md border px-0.5 py-2 text-center text-[11px] leading-tight break-words",
              state === "done" && "border-brand/50 bg-surface-2 text-ink",
              state === "current" && "border-human bg-surface-2 text-ink",
              state === "stopped" && "border-sev-1 bg-sev-1-bg text-sev-1",
              state === "pending" && "border-line text-muted-2")}>
            <KitIcon name={s.glyph} size={24} className="text-brand [--dp-icon-2:var(--accent)]" />
            {s.label}
            <span className="font-mono text-[10px] uppercase">{state}</span>
          </li>
        )
      })}
    </ol>
  )
}

function Shell({ id }: { id: string }) {
  const router = useRouter()
  const path = usePathname()
  const params = useSearchParams()
  const tab = TABS.some((t) => t.key === params.get("tab")) ? (params.get("tab") as string) : "sli"
  const { data: detail, isLoading, isError } = useLive(
    ["incident", id],
    () => unwrap(api.GET("/incidents/{incident_id}", { params: { path: { incident_id: id } } })),
  )
  const inc = detail?.incident
  const pageHeader = (
    <PageHeader
      eyebrow={`S2 Incident detail · ${inc?.scenario ?? "run"} · ${id}`}
      title={<TwoVoice machine="The chain ran." human="You decide what happens next." />}
      lead={inc?.summary ?? "Loading incident record and safety evidence."}
      actions={inc ? <><StateChip state={inc.status as IncidentState} /><SeverityBadge level={inc.severity as "SEV-1"} reason={inc.severity_reason} /></> : undefined}
    />
  )
  if (isLoading && !detail) {
    return (
      <div className="m1-enter">
        {pageHeader}
        <div className="grid gap-4 md:grid-cols-2" role="status" aria-busy aria-label="Loading incident">
          <div className="dp-skel h-48 rounded-lg" />
          <div className="dp-skel h-48 rounded-lg" />
        </div>
      </div>
    )
  }
  if (isError || !detail || !inc) {
    return (
      <div className="m1-enter">
        {pageHeader}
        <EmptyState title={`Incident ${id} unavailable`} next="Check that the backend stack is running and this incident ID exists." />
      </div>
    )
  }
  const history = detail.history ?? []
  const human = history.filter((h) => HUMAN_ROLES.has(h.role))
  const chain = history.find((h) => h.type.includes("chain_ended"))
  const stopped = chain ? String(chain.payload?.stage ?? "").toLowerCase() : null
  const reason = chain ? String(chain.payload?.reason ?? chain.note ?? "the chain ended") : null
  const done = STEP[inc.status] ?? 0

  return (
    <div className="m1-enter">
      {pageHeader}
      <p className="mb-4 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <EvidenceLabel kind="measured" />
        <span>autonomy <b className="font-mono">{inc.autonomy_level}</b></span>
        <span>updated {inc.updated_at ? <BstTime iso={inc.updated_at} /> : "—"}</span>
      </p>

      <div className="mb-6 grid gap-4 md:grid-cols-2">
        <section aria-label="Processing state" className="dp-card dp-card--machine dp-wm-corner-leaf dp-steep-in">
          <div className="dp-card__head justify-between">
            <h2 className="dp-caps text-muted-2">Processing: what the pipeline did</h2>
            <Sprite name="sardar" size={20} play="once" />
          </div>
          <Stepper done={done} stopped={stopped} />
          <p className="mt-2.5 font-mono text-xs text-muted-2">pipeline_status: {inc.pipeline_status}</p>
          <ol className="dp-vine mt-3 space-y-1.5 text-xs">
            {history.filter((h) => !HUMAN_ROLES.has(h.role)).map((h) => (
              <li key={h.seq} className="flex flex-wrap items-baseline gap-2">
                <BstTime iso={h.ts} className="text-muted-2" /><b className="font-mono">{h.type}</b>
                {sourceOf(h.decision_source) ? <DecisionSourceTag source={sourceOf(h.decision_source)!} /> : null}
                <span>{h.note}</span>
              </li>
            ))}
          </ol>
        </section>
        <section aria-label="Decision state" className="dp-lantern dp-wm-corner-leaf dp-pluck-in">
          <div className="dp-card__head justify-between">
            <h2 className="dp-caps text-muted-2">Decision: what a person decided</h2>
            <Sprite name="handoff" size={20} play="once" />
          </div>
          <p className="mb-2 font-mono text-xs text-muted-2">decision_status: {inc.decision_status}</p>
          {human.length ? (
            <ul className="dp-vine space-y-1.5 text-xs">{human.map((h) => (
              <li key={h.seq} data-tone="human"><BstTime iso={h.ts} className="text-muted-2" /> <b>{h.actor}</b> ({h.role}) {h.type}: {h.note}</li>
            ))}</ul>
          ) : (
            <div className="flex items-center gap-3">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/illustrations/A5.svg" alt="" width={64} height={44} className="h-11 w-auto shrink-0 text-human" />
              <p className="text-sm text-muted-foreground">No human decision yet. The approval timeout escalates; it never approves.</p>
            </div>
          )}
        </section>
      </div>

      {chain ? (
        <div role="alert" className="mb-6 rounded-md border border-sev-1 bg-sev-1-bg p-3 text-sm text-sev-1">
          <b>Chain ended{stopped ? ` at ${stopped}` : ""}.</b> {reason}. Observations are kept; replay after the cause is fixed.
        </div>
      ) : null}

      <Tabs value={tab} onValueChange={(v) => router.replace(`${path}?tab=${v}`, { scroll: false })}>
        <TabsList className="w-full flex-wrap justify-start gap-1 bg-transparent p-0 group-data-horizontal/tabs:h-auto">
          {TABS.map((t) => (
            <TabsTrigger key={t.key} value={t.key} className="min-h-11 flex-none border border-line px-4 text-ink data-[state=active]:border-human data-[state=active]:bg-surface-2">{t.label}</TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="sli" className="mt-4"><SliPanel embedded /></TabsContent>
        <TabsContent value="attribution" className="mt-4"><CourtBoard embedded /></TabsContent>
        <TabsContent value="blast" className="mt-4"><BlastRadius embedded /></TabsContent>
        <TabsContent value="plan" className="mt-4"><PlanSafety embedded /></TabsContent>
        <TabsContent value="history" className="mt-4 space-y-4"><AuditHistory embedded /><TrajectoryReplay embedded /></TabsContent>
      </Tabs>
    </div>
  )
}

/** S2. Owns the tabs; each track's tab component is mounted by key. */
export function IncidentShell({ id }: { id: string }) {
  return (
    <Suspense fallback={<div className="dp-skel h-64 rounded-lg" role="status" aria-busy aria-label="Loading incident" />}>
      <Shell id={id} />
    </Suspense>
  )
}

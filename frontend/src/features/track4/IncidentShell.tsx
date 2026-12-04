"use client"

import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { Suspense } from "react"
import { KitIcon } from "@/components/domain/KitIcon"
import { Ground } from "@/components/domain/Ground"
import { PageHeader } from "@/components/domain/PageHeader"
import { SampleTag } from "@/components/domain/SampleTag"
import { StateChip, type IncidentState } from "@/components/domain/StateChip"
import { SeverityBadge } from "@/components/domain/SeverityBadge"
import { DecisionSourceTag } from "@/components/domain/DecisionSourceTag"
import { TwoVoice } from "@/components/domain/Voice"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { IconName } from "@/lib/icon-names"
import { cn } from "@/lib/utils"
import { mocks } from "@/mocks"
import { SliPanel } from "../track1/SliPanel"
import { BlastRadius } from "../track2/BlastRadius"
import { CourtBoard } from "../track2/CourtBoard"
import { TrajectoryReplay } from "../track2/TrajectoryReplay"
import { AuditHistory } from "../track3/AuditHistory"
import { PlanSafety } from "../track3/PlanSafety"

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

function Stepper({ done }: { done: number }) {
  return (
    <ol className="grid grid-cols-4 gap-2 sm:grid-cols-8" aria-label="Pipeline stages">
      {STAGES.map((s, i) => (
        <li key={s.key} aria-current={i === done ? "step" : undefined}
          className={cn("flex min-h-16 min-w-0 flex-col items-center justify-center gap-1 rounded-md border px-0.5 py-2 text-center text-[11px] leading-tight break-words", i < done ? "border-brand/50 bg-surface-2 text-ink" : i === done ? "border-human bg-surface-2 text-ink" : "border-line text-muted-2")}>
          <KitIcon name={s.glyph} size={24} className="text-brand [--dp-icon-2:var(--accent)]" />
          {s.label}
        </li>
      ))}
    </ol>
  )
}

function Shell({ id }: { id: string }) {
  const router = useRouter()
  const path = usePathname()
  const params = useSearchParams()
  const tab = TABS.some((t) => t.key === params.get("tab")) ? (params.get("tab") as string) : "sli"
  const inc = mocks.incident
  return (
    <div className="m1-enter">
      <Ground name="terrace" />
      <PageHeader
        eyebrow={`S2 Incident detail · ${id}`}
        title={<TwoVoice machine="The chain ran." human="You decide what happens next." />}
        lead={inc.summary}
        actions={<><StateChip state={inc.status as IncidentState} /><SeverityBadge level={inc.severity as "SEV-1"} reason={inc.severity_reason} /></>}
      />
      <p className="mb-3 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">Showing sample data <SampleTag /> until Track 4 wires <code>GET /incidents/{"{id}"}</code>.</p>
      <div className="mb-6 grid gap-3 md:grid-cols-2">
        <section aria-label="Processing state" className="rounded-md border border-line bg-surface p-3">
          <h2 className="dp-caps mb-2 text-muted-2">Processing: what the pipeline did</h2>
          <Stepper done={5} />
        </section>
        <section aria-label="Decision state" className="rounded-md border border-line bg-surface p-3">
          <h2 className="dp-caps mb-2 text-muted-2">Decision: what a person decided</h2>
          <div className="flex flex-wrap items-center gap-2"><DecisionSourceTag source="ai_proposed" /><DecisionSourceTag source="rule_decided" /><StateChip state="AWAITING_APPROVAL" /></div>
          <p className="mt-2 text-sm text-muted-foreground">Nobody has approved the plan yet. The approval timeout escalates; it never approves.</p>
        </section>
      </div>
      <Tabs value={tab} onValueChange={(v) => router.replace(`${path}?tab=${v}`, { scroll: false })}>
        <TabsList className="h-auto w-full flex-wrap justify-start gap-1 bg-transparent p-0">
          {TABS.map((t) => (
            <TabsTrigger key={t.key} value={t.key} className="min-h-11 flex-none border border-line px-4 data-[state=active]:border-human data-[state=active]:bg-surface-2">{t.label}</TabsTrigger>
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
    <Suspense fallback={<div className="h-64 animate-pulse rounded-lg bg-surface-2" aria-busy aria-label="Loading incident" />}>
      <Shell id={id} />
    </Suspense>
  )
}

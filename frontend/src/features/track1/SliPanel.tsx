"use client"

import { useParams } from "next/navigation"
import { DecisionSourceTag } from "@/components/domain/DecisionSourceTag"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { Ground } from "@/components/domain/Ground"
import { PageHeader } from "@/components/domain/PageHeader"
import { Term } from "@/components/domain/Term"
import { TwoVoice } from "@/components/domain/Voice"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { count, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import { AdvancedPanel } from "./AdvancedPanel"
import { BurnLadder } from "./BurnLadder"
import { PathsPanel } from "./PathsPanel"
import { useAdvanced, useSli } from "./hooks"
import { Segmented } from "./Segmented"
import { Waterfall } from "./Waterfall"

const DEFAULT_SERVICE = "payments-api"

/** S3: SLI and exclusions. Mounted in the incident 'sli' tab and on /sli/[service]. */
export function SliPanel({ embedded = false }: { embedded?: boolean }) {
  const params = useParams<{ service?: string }>()
  const service = params?.service ?? DEFAULT_SERVICE
  const { sliReading: reading, sliHistory: history, sliBudgeting: budgeting, setSliReading, setSliHistory, setSliBudgeting } = useStore()
  const q = useSli(service, { reading, history, budgeting })
  const sli = q.data
  const advQ = useAdvanced(service, { budgeting })

  return (
    <div className="m1-enter">
      {embedded ? null : <Ground name="keyline" />}
      <PageHeader
        as={embedded ? "h2" : "h1"}
        eyebrow={`S3 SLI and exclusions · ${service}`}
        title={<TwoVoice machine="The sardar counts." human="The owner reads it." />}
        lead={<>The <Term id="sli">SLI</Term> is computed from raw requests with every exclusion counted and explained, so the number on a dashboard can be checked, not trusted.</>}
        actions={sli ? <DecisionSourceTag source="rule_decided" /> : undefined}
      />

      <div className="mb-5 flex flex-wrap items-center gap-4">
        <Tooltip>
          <TooltipTrigger asChild>
            <span><Segmented label="Reading" value={reading} onChange={setSliReading} options={[{ value: "corrected", label: "Corrected" }, { value: "part1", label: "Part I" }]} /></span>
          </TooltipTrigger>
          <TooltipContent className="max-w-80">Part I is the data as first published. Corrected applies the statement’s §17 errata, for example scenario B’s canary is 4,242 failures, not 4,080.</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger asChild>
            <span><Segmented label="History assumption" value={history} onChange={setSliHistory} options={[{ value: "sustained", label: "Sustained" }, { value: "clean", label: "Clean" }]} /></span>
          </TooltipTrigger>
          <TooltipContent className="max-w-80">Five minutes of data cannot fill a 1 h window. Sustained assumes the same rate held; clean assumes nothing failed before (§17 #5: scenario A’s 1 h is then 11.8×).</TooltipContent>
        </Tooltip>
        <Segmented label="Budgeting" value={budgeting} onChange={setSliBudgeting} options={[{ value: "occurrences", label: "Occurrences" }, { value: "timeslices", label: "Timeslices" }]} />
      </div>

      {q.isError ? (
        <EmptyState title="No SLI to show yet" next="Replay a scenario from the Scenarios screen (or run `python -m cli run-scenario A`), then this panel fills from the stored rows." />
      ) : !sli ? (
        <div className="h-64 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy aria-label="Loading the SLI" />
      ) : (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className={cn("inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 font-mono text-xs", sli.served_by === "primary" ? "border-line-strong" : "border-sev-2 text-sev-2")} data-testid="served-by">
              served by {sli.served_by === "primary" ? "request path" : "metric path (backup)"}
            </span>
            <span className={cn("inline-flex items-center rounded-sm border px-2 py-0.5 font-mono text-xs", sli.path_agreement ? "border-brand text-brand" : "border-sev-2 text-sev-2")} data-testid="path-agreement">
              {sli.path_agreement ? "paths agree" : "paths not compared"}
            </span>
            <span className="font-mono text-xs text-muted-2">config {sli.config_snapshot_id}</span>
          </div>
          <Waterfall sli={sli} />
          <BurnLadder sli={sli} />
          {advQ.data?.available ? <AdvancedPanel adv={advQ.data} service={service} /> : <PathsPanel sli={sli} />}
          <div className="grid gap-5 md:grid-cols-3">
            <section aria-labelledby="c13-title" className="rounded-lg border border-line bg-surface p-4 md:col-span-1">
              <h2 id="c13-title" className="text-lg font-semibold"><Term id="error-budget">Error budget</Term></h2>
              <p className="num mt-1 text-4xl">{sli.budget.consumed_pct}%</p>
              <p className="text-sm text-muted-foreground">of the 30-day budget spent in {sli.windows[0]?.window ?? "this window"}</p>
              <p className="mt-2 font-mono text-xs">{count(sli.budget.consumed)} of {count(sli.budget.total)} allowed failures · {count(sli.budget.remaining)} left</p>
              <EvidenceLabel kind={sli.evidence_label} className="mt-2" />
            </section>
            <section aria-labelledby="canary-title" className="rounded-lg border border-line bg-surface p-4">
              <h2 id="canary-title" className="text-lg font-semibold"><Term id="canary">Canary</Term> health</h2>
              {sli.canary_health == null ? <p className="mt-2 text-sm text-muted-foreground">No canary traffic in this window.</p> : (
                <><p className="num mt-1 text-4xl">{pct(sli.canary_health)}</p><p className="text-sm text-muted-foreground">of canary requests failed. Excluded from the edge SLI, never hidden.</p></>
              )}
              <EvidenceLabel kind={sli.evidence_label} className="mt-2" />
            </section>
            <section aria-labelledby="shed-title" className="rounded-lg border border-line bg-surface p-4">
              <h2 id="shed-title" className="text-lg font-semibold">Shed rate</h2>
              <p className="num mt-1 text-4xl">{pct(sli.shed_rate ?? 0, 1)}</p>
              <p className="text-sm text-muted-foreground">of all requests answered 429 by the mesh rate limiter (§17 #9). Not an application failure.</p>
              <EvidenceLabel kind={sli.evidence_label} className="mt-2" />
            </section>
          </div>
          {sli.assumption_note ? <p className="rounded-md border border-dashed border-line-strong p-3 text-sm text-muted-foreground"><b className="text-ink">Assumption.</b> {sli.assumption_note}</p> : null}
          <p className="text-xs text-muted-2">Every number above is <EvidenceLabel kind="measured" /> from stored requests, not re-ingested on each change.</p>
        </div>
      )}
    </div>
  )
}

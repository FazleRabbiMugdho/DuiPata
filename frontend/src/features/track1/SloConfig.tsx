"use client"

import { useMutation, useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import YAML from "yaml"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { Ground } from "@/components/domain/Ground"
import { PageHeader } from "@/components/domain/PageHeader"
import { Term } from "@/components/domain/Term"
import { TwoVoice } from "@/components/domain/Voice"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { api, ApiError, unwrap } from "@/lib/api/client"
import { burn, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import { useSli, useSlo, type Exclusion, type SliResult } from "./hooks"

const SERVICE = "payments-api"

/** S8: edit the objective and exclusions, see the recompute before saving, save as platform-engineer only. */
export function SloConfig() {
  const slo = useSlo()
  const role = useStore((s) => s.role)
  const qc = useQueryClient()
  const cfg = slo.data?.config
  const [objective, setObjective] = useState("")
  const [days, setDays] = useState("")
  const [rules, setRules] = useState<Exclusion[]>([])
  useEffect(() => {
    if (!cfg) return
    setObjective(String(cfg.services[SERVICE]?.objective ?? ""))
    setDays(String(cfg.services[SERVICE]?.window_days ?? ""))
    setRules(cfg.exclusions)
  }, [cfg])

  const obj = Number(objective)
  const objValid = obj > 0 && obj < 1
  const saved = useSli(SERVICE, {}, !!cfg)
  const preview = useSli(SERVICE, { objective: obj }, !!cfg && objValid)
  const dirty = !!cfg && (obj !== cfg.services[SERVICE]?.objective || Number(days) !== cfg.services[SERVICE]?.window_days || rules.some((r, i) => r.enabled !== cfg.exclusions[i]?.enabled))
  const canSave = role === "platform-engineer"

  const save = useMutation({
    mutationFn: async () => {
      const next = structuredClone(cfg!) as typeof cfg
      next!.services[SERVICE].objective = obj
      next!.services[SERVICE].window_days = Number(days)
      next!.exclusions = rules
      return (await unwrap(api.PUT("/slo", { body: { yaml: YAML.stringify(next), rationale: "edited on S8" } }))).data as { snapshot_id: string; recomputed_incidents: string[] }
    },
    onSuccess: (r) => {
      toast.success(`Saved. Config snapshot ${r.snapshot_id}`, { description: `${r.recomputed_incidents.length} open incident(s) recomputed from stored data. Nothing was re-ingested.` })
      void qc.invalidateQueries({ queryKey: ["slo"] })
      void qc.invalidateQueries({ queryKey: ["sli"] })
    },
    onError: (e) => toast.error(e instanceof ApiError ? `${e.error}: ${e.message}` : "Could not save"),
  })

  return (
    <div className="m1-enter">
      <Ground name="venation" />
      <PageHeader
        eyebrow="S8 SLO config · /slo"
        title={<TwoVoice machine="Set the target." human="See it recompute." />}
        lead={<>Change the <Term id="slo">SLO</Term> or an exclusion and watch the indicator, budget and ladder move, from the rows already stored.</>}
      />
      {slo.isError || !cfg ? (
        <EmptyState title={slo.isError ? "The API is not reachable" : "Loading the SLO"} next="Start the stack (make up-core) and replay a scenario, then edit the target here." />
      ) : (
        <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
          <form className="dp-card dp-card--human dp-wm-corner-leaf dp-steep-in space-y-5" onSubmit={(e) => { e.preventDefault(); if (canSave && dirty && objValid) save.mutate() }} aria-label="SLO settings">
            <div className="space-y-1.5">
              <Label htmlFor="objective">Objective for {SERVICE}</Label>
              <Input id="objective" inputMode="decimal" value={objective} onChange={(e) => setObjective(e.target.value)} aria-invalid={!objValid} className="h-11 font-mono" />
              <p className={cn("text-xs", objValid ? "text-muted-foreground" : "text-sev-1")}>{objValid ? `${(obj * 100).toFixed(3)}% of requests must succeed.` : "Enter a value between 0 and 1, for example 0.999."}</p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="days">Window (days)</Label>
              <Input id="days" inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} className="h-11 font-mono" />
              <p className="text-xs text-muted-foreground">Sets the <Term id="error-budget">error budget</Term> size. Applied on save.</p>
            </div>
            <fieldset className="space-y-2">
              <legend className="mb-1 text-sm font-medium">Exclusions</legend>
              {rules.map((r, i) => (
                <div key={r.id} className="flex min-h-11 items-center justify-between gap-3 rounded-md border border-line px-3">
                  <Label htmlFor={`rule-${r.id}`} className="flex-1 flex-col items-start gap-0"><span className="font-mono text-sm">{r.id}</span><span className="text-xs font-normal text-muted-foreground">{r.explain}</span></Label>
                  <Switch id={`rule-${r.id}`} checked={r.enabled} onCheckedChange={(v) => setRules(rules.map((x, j) => (j === i ? { ...x, enabled: v } : x)))} aria-label={`${r.id} enabled`} />
                </div>
              ))}
            </fieldset>
            <div>
              <button
                type="submit"
                disabled={!canSave || !dirty || !objValid || save.isPending}
                className="inline-flex min-h-11 w-full items-center justify-center rounded-md bg-human px-4 text-sm font-semibold text-on-accent disabled:cursor-not-allowed disabled:bg-surface-2 disabled:text-muted-foreground disabled:ring-1 disabled:ring-inset disabled:ring-[var(--line)]"
              >
                {save.isPending ? "Saving…" : "Save as new snapshot"}
              </button>
              {!canSave ? <p className="mt-2 text-xs text-muted-foreground" data-testid="needs-role">requires platform-engineer (you are {role})</p> : null}
              <p className="mt-2 font-mono text-xs text-muted-2">active {slo.data?.snapshot_id}</p>
            </div>
          </form>
          <Preview before={saved.data} after={objValid ? preview.data : undefined} />
        </div>
      )}
    </div>
  )
}

function Preview({ before, after }: { before?: SliResult; after?: SliResult }) {
  const rows = useMemo(() => {
    if (!before || !after) return []
    const w = (s: SliResult) => Object.fromEntries(s.windows.map((x) => [x.window, x.burn]))
    const bw = w(before), aw = w(after)
    return [
      { k: "Indicator (error rate)", a: pct(before.error_rate), b: pct(after.error_rate) },
      { k: "Budget spent", a: `${before.budget.consumed_pct}%`, b: `${after.budget.consumed_pct}%` },
      { k: "Allowed failures (30 d)", a: before.budget.total.toLocaleString("en-US"), b: after.budget.total.toLocaleString("en-US") },
      ...Object.keys(bw).filter((x) => ["5m", "30m", "1h", "6h"].includes(x)).map((k) => ({ k: `Burn ${k}`, a: burn(bw[k]), b: burn(aw[k]) })),
      ...before.tiers.map((t, i) => ({ k: `Tier ${t.tier} (${t.action})`, a: t.fired ? "FIRED" : "not fired", b: after.tiers[i].fired ? "FIRED" : "not fired" })),
    ]
  }, [before, after])
  return (
    <section aria-labelledby="preview-title" className="dp-slip dp-wm-corner-leaf dp-steep-in">
      <header className="mb-3 flex items-center justify-between gap-2">
        <h2 id="preview-title" className="text-base font-semibold">Live preview</h2>
        <EvidenceLabel kind="measured" />
      </header>
      {rows.length === 0 ? <p className="text-sm text-muted-foreground">Replay a scenario to preview a change.</p> : (
        <table className="w-full text-sm">
          <caption className="sr-only">Saved value against the preview of the objective you typed</caption>
          <thead><tr className="text-left text-xs text-muted-2"><th className="py-2 font-medium">Measure</th><th className="py-2 font-medium">Saved</th><th className="py-2 font-medium">Preview</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.k} className="border-t border-line">
                <td className="py-2.5">{r.k}</td>
                <td className="num py-2.5">{r.a}</td>
                <td className={cn("num py-2.5", r.a !== r.b && "text-human")} data-changed={r.a !== r.b}>{r.a !== r.b ? "→ " : ""}{r.b}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="mt-3 text-xs text-muted-foreground">Preview recomputes from the stored rows with your objective. Window and exclusion edits take effect when saved.</p>
    </section>
  )
}

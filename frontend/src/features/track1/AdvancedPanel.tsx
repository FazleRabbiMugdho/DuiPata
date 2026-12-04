"use client"

import { useState } from "react"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { KitIcon } from "@/components/domain/KitIcon"
import { Term } from "@/components/domain/Term"
import { API_BASE } from "@/lib/api/client"
import { burn, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import type { Advanced, Subject } from "./hooks"
import { Segmented } from "./Segmented"
import { Spark } from "./Spark"

const PAGE_FACTOR = 14.4
type Kind = "availability" | "latency"

/** Part II (R8): 72 h of counters. Availability and latency are separate indicators; a merchant can breach inside a healthy total. */
export function AdvancedPanel({ adv, service }: { adv: Advanced; service: string }) {
  const [kind, setKind] = useState<Kind>("availability")
  const [win, setWin] = useState("5m")
  const sparks = (kind === "latency" ? adv.spark?.latency : adv.spark?.availability) ?? {}
  const windows = Object.keys(sparks)
  const data = sparks[win] ?? sparks[windows[0]]
  const lat = adv.latency
  return (
    <section aria-labelledby="adv-title" className="space-y-5 rounded-lg border border-line bg-surface p-4" data-testid="advanced-panel">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="adv-title" className="text-lg font-semibold">72 hours of counters</h2>
        <div className="flex flex-wrap items-center gap-2">
          <EvidenceLabel kind="measured" />
          <ExportMenu service={service} />
        </div>
      </header>
      <div className="flex flex-wrap items-center gap-3">
        <Segmented label="Indicator" value={kind} onChange={setKind} options={[{ value: "availability", label: "Availability" }, { value: "latency", label: lat ? `Latency (≤ ${lat.threshold_ms} ms)` : "Latency", hint: lat?.gap ?? undefined }]} />
        {windows.length > 1 ? <Segmented label="Window" value={win} onChange={setWin} options={windows.map((w) => ({ value: w, label: w }))} /> : null}
        {kind === "latency" && lat?.fast_burn ? <span className="inline-flex items-center gap-1 rounded-sm border border-sev-2 bg-sev-2-bg px-2 py-0.5 text-xs font-semibold text-sev-2"><KitIcon name="dp-latency" size={16} />fast burn now</span> : null}
      </div>
      {data ? <Spark data={data} title={`${kind} burn rate over 72 hours, ${win} window`} factor={PAGE_FACTOR} /> : <p className="text-sm text-muted-foreground">No series for this indicator in the run.</p>}
      {kind === "latency" && lat ? (
        <ul className="grid gap-2 sm:grid-cols-4" aria-label="Latency burn per window">
          {lat.windows.filter((w) => ["5m", "30m", "1h", "6h"].includes(w.window)).map((w) => (
            <li key={w.window} className="rounded-md border border-line p-2"><span className="dp-caps text-muted-2">{w.window}</span><p className="num text-xl">{burn(w.burn)}</p><p className="text-xs text-muted-foreground">{pct(w.error_rate, 1)} slower than {lat.threshold_ms} ms</p></li>
          ))}
        </ul>
      ) : null}
      {kind === "latency" && lat?.gap ? <p className="rounded-md border border-dashed border-line-strong p-3 text-sm">{lat.gap}</p> : null}
      {adv.join_note ? <p className="rounded-md border border-dashed border-line-strong p-3 text-sm text-muted-foreground" data-testid="join-note"><b className="text-ink">Assumption.</b> {adv.join_note}</p> : null}
      <SubjectTable title="Merchants" blurb={<>Each merchant is judged on its own, so one can breach inside a healthy aggregate.</>} rows={adv.merchants ?? []} />
      <SubjectTable title="Routes" blurb={<>A route with too few requests cannot page: <Term id="burn-ladder">low traffic is a finding, not an alarm</Term>.</>} rows={adv.routes ?? []} />
    </section>
  )
}

function SubjectTable({ title, blurb, rows }: { title: string; blurb: React.ReactNode; rows: Subject[] }) {
  if (!rows.length) return null
  return (
    <div>
      <h3 className="text-base font-semibold">{title}</h3>
      <p className="mb-2 text-sm text-muted-foreground">{blurb}</p>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={`${title}, scrollable`}>
        <table className="w-full min-w-[28rem] text-left text-sm">
          <caption className="sr-only">{title} judged on their own SLI</caption>
          <thead><tr className="text-xs text-muted-2"><th className="py-2 pr-3 font-medium">Name</th><th className="py-2 pr-3 font-medium">State</th><th className="py-2 font-medium">Evidence</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} className={cn("border-t border-line", r.low_traffic && "text-muted-foreground")} data-low-traffic={r.low_traffic} data-breach={r.breach}>
                <td className="py-2.5 pr-3 font-mono text-xs">{r.name}</td>
                <td className="py-2.5 pr-3">
                  {r.breach ? <span className="inline-flex items-center gap-1 rounded-sm border border-sev-1 bg-sev-1-bg px-2 py-0.5 text-xs font-semibold text-sev-1"><KitIcon name="dp-burn" size={16} />BREACH</span>
                    : r.low_traffic ? <span className="inline-flex items-center gap-1 rounded-sm border border-dashed border-line-strong px-2 py-0.5 text-xs"><KitIcon name="dp-abstain" size={16} />low traffic</span>
                    : <span className="text-xs">within objective</span>}
                </td>
                <td className="py-2.5 text-xs">{r.text}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

/** Download the generated YAML. Fetched with the role headers, saved as a file. */
function ExportMenu({ service }: { service: string }) {
  const { role, actor } = useStore.getState()
  const get = async (path: string, name: string) => {
    const r = await fetch(`${API_BASE}${path}`, { headers: { "X-DuiPata-Role": role, "X-DuiPata-Actor": actor } })
    if (!r.ok) return
    const url = URL.createObjectURL(await r.blob())
    const a = Object.assign(document.createElement("a"), { href: url, download: name })
    a.click()
    URL.revokeObjectURL(url)
  }
  const btn = "inline-flex min-h-11 items-center gap-2 rounded-md border border-line-strong px-3 text-sm font-medium hover:border-brand"
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Export">
      <button type="button" className={btn} onClick={() => void get(`/export/openslo/${service}`, `${service}.openslo.yaml`)}><KitIcon name="dp-schema-check" size={16} />OpenSLO</button>
      <button type="button" className={btn} onClick={() => void get(`/export/prometheus-rules/${service}`, `${service}.rules.yaml`)}><KitIcon name="dp-query" size={16} />Prometheus rules</button>
    </div>
  )
}

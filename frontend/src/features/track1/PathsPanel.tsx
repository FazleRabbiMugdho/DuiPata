import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { Sprite } from "@/components/domain/Sprite"
import { Term } from "@/components/domain/Term"
import { pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { SliResult } from "./hooks"

/** R1 dual path (App. A.3, §14C): the same SLI from request rows and from metric series. They must agree within the tolerance. */
export function PathsPanel({ sli }: { sli: SliResult }) {
  const row = (name: string, v: number | null | undefined, serving: boolean) => (
    <div className={cn("flex items-center justify-between gap-3 rounded-md border px-3 py-2", serving ? "border-brand" : "border-line")}>
      <span><span className="font-mono text-sm">{name}</span>{serving ? <span className="ml-2 text-xs text-brand">● serving</span> : null}</span>
      <span className="num text-xl">{v == null ? <span className="text-sm font-normal text-muted-foreground">unavailable</span> : pct(v, 3)}</span>
    </div>
  )
  return (
    <section aria-labelledby="paths-title" className="dp-card dp-card--machine dp-wm-corner-leaf dp-steep-in">
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="paths-title" className="flex items-center gap-2 text-base font-semibold">
          <Sprite name="ripple" size={18} play="once" className="text-brand" />
          Two <Term id="sli">SLI</Term> paths
        </h2>
        <EvidenceLabel kind={sli.evidence_label} />
      </header>
      <div className="grid gap-2 sm:grid-cols-2">
        {row("request path (rows)", sli.request_path_sli, sli.served_by === "primary")}
        {row("metric path (series)", sli.metric_path_sli, sli.served_by === "backup")}
      </div>
      <p className="mt-3 text-sm" data-testid="paths-verdict">
        {sli.path_diff_pp != null ? (
          <><span className={sli.path_agreement ? "text-brand" : "text-sev-2"}>{sli.path_agreement ? "They agree" : "They disagree"}</span> by {sli.path_diff_pp} percentage points (tolerance 0.1).</>
        ) : sli.served_by === "backup" ? (
          <span className="text-sev-2">The request path is unavailable, so the metric path answers alone and is labelled backup.</span>
        ) : (
          <span className="text-sev-2">The metric path is unavailable; the request path answers alone and nothing cross-checks it.</span>
        )}
      </p>
    </section>
  )
}

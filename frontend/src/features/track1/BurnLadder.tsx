import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { KitIcon } from "@/components/domain/KitIcon"
import { Sprite } from "@/components/domain/Sprite"
import { Term } from "@/components/domain/Term"
import { burn } from "@/lib/format"
import { cn } from "@/lib/utils"
import type { SliResult } from "./hooks"

/** C2: four tiers, each needs BOTH its long and short window burning. Fill is M20. The single window sits beside, unused. */
export function BurnLadder({ sli }: { sli: SliResult }) {
  const scale = Math.max(...sli.tiers.flatMap((t) => [t.long_burn, t.short_burn, t.factor]), sli.single_window_burn, 1) * 1.05
  return (
    <section aria-labelledby="c2-title" className="dp-card dp-card--human dp-wm-corner-leaf dp-steep-in">
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="c2-title" className="flex items-center gap-2 text-base font-semibold">
          <Sprite name="ember" size={18} play="loop" className="text-human" />
          Two windows must agree
        </h2>
        <EvidenceLabel kind={sli.evidence_label} />
      </header>
      <div className="grid gap-4 lg:grid-cols-[1fr_14rem]">
        <ol className="space-y-4">
          {sli.tiers.map((t) => (
            <li key={t.tier} className={cn("rounded-md border p-3", t.fired ? "border-human bg-surface-2" : "border-line")} data-fired={t.fired}>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                <b>Tier {t.tier}</b>
                <span className="font-mono text-xs text-muted-foreground">{t.long} and {t.short} at ≥ {t.factor}×</span>
                <span className="ml-auto flex items-center gap-2">
                  <span className={cn("inline-flex items-center gap-1 rounded-sm border px-2 py-0.5 text-xs font-semibold", t.fired ? "border-sev-1 bg-sev-1-bg text-sev-1" : "border-line-strong text-muted-foreground")}>
                    <KitIcon name={t.fired ? "dp-burn" : "dp-resolved"} size={16} />{t.fired ? "FIRED" : "not fired"}
                  </span>
                  <span className="rounded-sm border border-line-strong px-2 py-0.5 font-mono text-xs uppercase">{t.action}</span>
                </span>
              </div>
              {(["long", "short"] as const).map((w) => {
                const v = w === "long" ? t.long_burn : t.short_burn
                const hit = v >= t.factor
                return (
                  <div key={w} className="mb-1 flex items-center gap-2 text-xs">
                    <span className="w-20 shrink-0 font-mono text-muted-foreground">{w} {w === "long" ? t.long : t.short}</span>
                    <div className="relative h-3 flex-1 rounded-sm bg-line" aria-hidden>
                      <div className={cn("m20-fill h-3 rounded-sm", hit ? "bg-sev-1" : "bg-brand")} style={{ ["--fill" as string]: Math.min(v / scale, 1) }} />
                      <span className="absolute inset-y-[-3px] w-0.5 bg-human" style={{ left: `${(t.factor / scale) * 100}%` }} />
                    </div>
                    <span className="num w-16 shrink-0 text-right text-sm">{burn(v)}</span>
                  </div>
                )
              })}
            </li>
          ))}
        </ol>
        <aside className="dp-slip text-sm" aria-label="Single window">
          <p className="dp-caps text-muted-2">single window</p>
          <p className="num text-3xl">{burn(sli.single_window_burn)}</p>
          <p className="mt-1 text-xs text-muted-foreground">The raw 5-minute rate. Shown beside the ladder and <b>not used to page</b>: one window pages on noise. <Term id="burn-ladder">Why two windows</Term></p>
        </aside>
      </div>
      <p className="mt-3 text-xs text-muted-foreground">Tiers 3 and 4 raise a ticket, not a page (config, allowed by the statement FAQ). The amber tick marks each tier’s factor.</p>
    </section>
  )
}

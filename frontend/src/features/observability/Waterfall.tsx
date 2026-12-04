import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { Sprite } from "@/components/domain/Sprite"
import { Term } from "@/components/domain/Term"
import { count, pct } from "@/lib/format"
import type { SliResult } from "./hooks"
import { waterfall } from "./waterfall-math"

/** C1: the dashboard’s raw number steps down, rule by rule, to what users actually saw (M19). */
export function Waterfall({ sli }: { sli: SliResult }) {
  const { raw, steps } = waterfall(sli)
  const max = Math.max(raw.rate, 1e-9)
  let prev = 1
  return (
    <section aria-labelledby="c1-title" className="dp-slip dp-wm-corner-leaf dp-steep-in">
      <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="c1-title" className="flex items-center gap-2 text-base font-semibold">
          <Sprite name="scales" size={18} play="once" className="text-brand" />
          What users saw, not what the dashboard said
        </h2>
        <EvidenceLabel kind={sli.evidence_label} />
      </header>
      <ol className="space-y-3">
        <li>
          <Row label="Dashboard (raw, nothing excluded)" value={pct(raw.rate)} sub={`${count(raw.errors)} failed of ${count(raw.total)} requests`} from={1} to={1} tone="raw" />
        </li>
        {steps.map((s) => {
          const to = s.rate / max
          const el = (
            <li key={s.id} data-evidence-id={`rule:${s.id}`}>
              <Row
                label={s.label}
                value={pct(s.rate)}
                sub={s.disabled ? s.explanation : s.explanation}
                from={prev}
                to={to}
                tone={s.disabled ? "off" : "step"}
                extra={s.without === null ? "rule off" : <>SLI without this rule: <b className="font-mono">{pct(s.without)}</b></>}
              />
            </li>
          )
          prev = to
          return el
        })}
        <li>
          <Row label="Edge SLI error rate (what users saw)" value={pct(sli.error_rate)} sub={<>{count(sli.good)} good of {count(sli.total)}. <Term id="burn-rate" /> {sli.single_window_burn.toFixed(1)}×</>} from={prev} to={sli.error_rate / max} tone="net" />
        </li>
      </ol>
    </section>
  )
}

function Row({ label, value, sub, from, to, tone, extra }: { label: string; value: string; sub: React.ReactNode; from: number; to: number; tone: "raw" | "step" | "off" | "net"; extra?: React.ReactNode }) {
  const bar = { raw: "bg-ink/70", step: "bg-human", off: "pattern-A8 border border-dashed border-line-strong", net: "bg-brand" }[tone]
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="font-mono text-sm">{label}</span>
        <span className={`num text-2xl ${tone === "net" ? "text-brand" : ""}`}>{value}</span>
      </div>
      <div className="mt-1 h-3 rounded-sm bg-line" aria-hidden>
        <div className={`m19-bar h-3 rounded-sm ${bar}`} style={{ ["--from" as string]: from, ["--to" as string]: Math.max(to, 0.004) }} />
      </div>
      <p className="mt-1 text-xs text-muted-foreground">{sub}{extra ? <> · {extra}</> : null}</p>
    </div>
  )
}

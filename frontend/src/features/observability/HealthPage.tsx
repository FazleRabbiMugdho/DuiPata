"use client"

import { BstTime } from "@/components/domain/BstTime"
import { DegradedBanner } from "@/components/domain/DegradedBanner"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { Ground } from "@/components/domain/Ground"
import { KitIcon } from "@/components/domain/KitIcon"
import { PageHeader } from "@/components/domain/PageHeader"
import { Sprite } from "@/components/domain/Sprite"
import { Term } from "@/components/domain/Term"
import { TwoVoice } from "@/components/domain/Voice"
import Link from "next/link"
import { burn, count, pct } from "@/lib/format"
import { cn } from "@/lib/utils"
import { WorkerTiles } from "@/features/remediation/WorkerTiles"
import { useHealth, type Health } from "./hooks"

type Alert = NonNullable<Health["alerts"]>[number]

/** S9: the platform watching itself (R13, 14B). Numbers refresh every 2 s; only the live dot pulses, never a value being read. */
export function HealthPage() {
  const q = useHealth()
  const h = q.data
  return (
    <div className="m1-enter">
      <Ground name="keyline" />
      <PageHeader
        eyebrow="S9 Platform health · /health"
        title={<TwoVoice machine="The platform watches itself." human="You watch the platform." />}
        lead="Three alerts and a dead-man's switch observe DuiPata's own worker, burn rate and self-healing, so a silent failure cannot hide."
      />
      {q.isError ? (
        <EmptyState title="The API is not reachable" next="Start the stack (make up-core). This page reads GET /platform/health every two seconds." />
      ) : !h ? (
        <div className="space-y-5" role="status" aria-busy aria-label="Loading platform health">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
            {Array.from({ length: 5 }, (_, i) => (
              <div key={i} className="dp-skel h-28 rounded-lg" />
            ))}
          </div>
          <div className="grid gap-5 lg:grid-cols-2">
            <div className="dp-skel h-56 rounded-lg" />
            <div className="dp-skel h-56 rounded-lg" />
          </div>
        </div>
      ) : (
        <Body h={h} />
      )}
    </div>
  )
}

function Tile({ title, value, sub, tone }: { title: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "bad" | "ok" }) {
  return (
    <section className={cn("dp-card dp-steep-in", tone === "bad" ? "dp-card--refused" : "dp-card--machine")} aria-label={title}>
      <p className="dp-caps flex items-center gap-2 text-muted-2">
        <Sprite name={tone === "bad" ? "ember" : "pulse"} size={14} play="loop" />
        {title}
      </p>
      <p className={cn("num mt-1 text-2xl md:text-3xl", tone === "bad" && "text-sev-1", tone === "ok" && "text-brand")}>{value}</p>
      {sub ? <p className="mt-1 text-xs text-muted-foreground">{sub}</p> : null}
      <EvidenceLabel kind="measured" className="mt-2" />
    </section>
  )
}

function Body({ h }: { h: Health }) {
  const svc = h.services?.[0] as { service: string; request_rate_per_min: number; user_visible_error_rate: number; budget_remaining: number; burn: Record<string, number>; excluded_by_rule: Record<string, number> } | undefined
  const w = h.worker as { heartbeat_age_s: number | null; queue_depth: number; oldest_age_s: number | null; done: number; failed: number; dead: number; actions: Record<string, number> } | null
  const own = h.own as { requests: number; errors_5xx: number; p50_ms: number | null; p95_ms: number | null; p99_ms: number | null; method: string; objective: number; slo_met: boolean | null } | null
  const blind = h.monitoring_blind as { since: string; reason: string } | null
  const stale = w?.heartbeat_age_s == null || w.heartbeat_age_s > 15
  return (
    <div className="space-y-5">
      {blind ? (
        <div className="space-y-3" data-testid="blind">
          <DegradedBanner variant="source-degraded" message={`Monitoring is blind: ${blind.reason}. Alerts evaluated inside DuiPata still work; the external path does not.`} />
          <EmptyState title="Monitoring is blind" illustration="A3" next="The dead-man's switch has stopped reporting. Check Prometheus, then the Collector." className="py-6" />
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        <Tile title="Request rate" value={svc ? `${count(Math.round(svc.request_rate_per_min))}/min` : "no data"} sub={svc?.service} />
        <Tile title="User-visible error rate" value={svc ? pct(svc.user_visible_error_rate) : "no data"} sub="after exclusions" tone={svc && svc.user_visible_error_rate > 0.001 ? "bad" : "ok"} />
        <Tile title="Burn 5m" value={svc ? burn(svc.burn["5m"] ?? 0) : "no data"} sub={<Term id="burn-rate">burn rate</Term>} />
        <Tile title="Burn 1h" value={svc ? burn(svc.burn["1h"] ?? 0) : "no data"} sub="long window" />
        <Tile title="Budget remaining" value={svc ? count(Math.round(svc.budget_remaining)) : "no data"} sub={<Term id="error-budget">failures left</Term>} />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-labelledby="ex-title" className="dp-card dp-wm-corner-leaf dp-steep-in">
          <h2 id="ex-title" className="mb-2 flex items-center gap-2 text-base font-semibold">
            <Sprite name="shears" size={18} play="once" className="text-human" />
            Excluded per rule
          </h2>
          {svc && Object.keys(svc.excluded_by_rule).length ? (
            <table className="w-full text-sm"><caption className="sr-only">Requests removed from the SLI by each exclusion rule</caption>
              <tbody>{Object.entries(svc.excluded_by_rule).map(([k, v]) => <tr key={k} className="border-t border-line first:border-0"><td className="py-2 font-mono text-xs">{k}</td><td className="num py-2 text-right">{count(v)}</td></tr>)}</tbody>
            </table>
          ) : <p className="text-sm text-muted-foreground">Nothing excluded yet. Replay a scenario to see what each rule removes.</p>}
        </section>

        <div className="space-y-5">
          <section aria-labelledby="wk-title" className="dp-card dp-card--machine dp-steep-in">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h2 id="wk-title" className="flex items-center gap-2 text-base font-semibold">
                <Sprite name="pulse" size={18} play="loop" className="text-brand" />
                Worker
              </h2>
              <div className="dp-hb w-28" data-state={stale ? "dead" : "alive"} aria-hidden>
                <svg viewBox="0 0 200 56">
                  <path className="base" d="M0 28 H64 L74 10 L86 46 L96 28 H200" fill="none" strokeWidth="2" />
                  <path className="trace" d="M0 28 H64 L74 10 L86 46 L96 28 H200" fill="none" strokeWidth="2.4" />
                  <path className="flat" d="M0 28 H200" fill="none" strokeWidth="2" />
                </svg>
              </div>
            </div>
            <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
              <Stat k="Heartbeat age" v={w?.heartbeat_age_s == null ? "none" : `${w.heartbeat_age_s} s`} bad={stale} />
              <Stat k="Queue depth" v={String(w?.queue_depth ?? 0)} />
              <Stat k="Oldest pending" v={w?.oldest_age_s == null ? "empty" : `${Math.round(w.oldest_age_s)} s`} />
              <Stat k="Actions ok" v={String(w?.actions?.action_executed ?? 0)} />
              <Stat k="Actions refused" v={String(w?.actions?.action_refused ?? 0)} />
              <Stat k="Rows failed / dead" v={`${w?.failed ?? 0} / ${w?.dead ?? 0}`} />
            </dl>
            <p className="mt-3 text-xs text-muted-foreground">Seen API instances: {(h.instances_seen ?? []).length ? (h.instances_seen as { instance: string; seen: string }[]).map((i) => <span key={i.instance} className="mr-2 font-mono">{i.instance} <BstTime iso={i.seen} className="text-muted-2" /></span>) : "none yet"}</p>
          </section>
          <WorkerTiles />
        </div>
      </div>

      <section aria-labelledby="al-title" className="rounded-lg border border-line bg-surface p-4">
        <h2 id="al-title" className="mb-3 text-lg font-semibold">Alerts</h2>
        <ul className="space-y-3">{(h.alerts ?? []).map((a) => <AlertRow key={a.id} a={a} />)}</ul>
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section aria-labelledby="own-title" className="rounded-lg border border-line bg-surface p-4" data-testid="own-slo">
          <h2 id="own-title" className="mb-1 text-lg font-semibold">DuiPata’s own SLO</h2>
          <p className="num text-3xl">{h.own_slo == null ? "no traffic yet" : pct(h.own_slo, 2)}</p>
          <p className="text-sm text-muted-foreground">of API requests were not 5xx (objective {own ? pct(own.objective, 0) : "99%"}). {own?.slo_met === true ? "Met." : own?.slo_met === false ? "Not met." : ""}</p>
          <EvidenceLabel kind="measured" className="mt-2" />
        </section>
        <section aria-labelledby="lat-title" className="rounded-lg border border-line bg-surface p-4" data-testid="latency-card">
          <h2 id="lat-title" className="mb-1 text-lg font-semibold">API latency</h2>
          <p className="num text-3xl">{own?.p95_ms == null ? "no traffic yet" : `${own.p95_ms} ms p95`}</p>
          <p className="text-sm text-muted-foreground">p50 {own?.p50_ms ?? "-"} ms · p99 {own?.p99_ms ?? "-"} ms · {own?.requests ?? 0} requests</p>
          <p className="mt-2 text-xs text-muted-foreground"><b className="text-ink">Method.</b> {own?.method}</p>
          <LlmStatusLine llm={h.llm} />
          <EvidenceLabel kind="measured" className="mt-2" />
        </section>
      </div>
    </div>
  )
}

function Stat({ k, v, bad }: { k: string; v: string; bad?: boolean }) {
  return <div><dt className="text-xs text-muted-2">{k}</dt><dd className={cn("num text-xl", bad && "text-sev-1")}>{v}</dd></div>
}

function AlertRow({ a }: { a: Alert }) {
  const firing = a.state === "firing"
  const watchdog = a.id === "DuiPataWatchdog"
  return (
    <li className={cn("rounded-md border p-3", firing && !watchdog ? "border-sev-1 bg-sev-1-bg" : "border-line")} data-alert={a.id} data-state={a.state}>
      <div className="flex flex-wrap items-center gap-2">
        <span className={cn("inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-xs font-semibold uppercase", firing ? (watchdog ? "border-brand text-brand" : "border-sev-1 text-sev-1") : "border-line-strong text-muted-foreground")}>
          {firing && !watchdog ? (
            <Sprite name="bell" size={16} play="loop" />
          ) : (
            <KitIcon name={firing ? "dp-dead-man" : "dp-resolved"} size={16} />
          )}
          {watchdog && firing ? "always firing" : a.state}
        </span>
        <b className="font-mono text-sm">{a.id}</b>
        <span className="text-sm text-muted-foreground">{a.name}</span>
        {a.severity && a.severity !== "none" ? <span className="rounded-sm border border-line-strong px-1.5 font-mono text-[11px] uppercase">{a.severity}</span> : null}
      </div>
      <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
        <div><dt className="text-muted-2">Condition</dt><dd>{a.condition}</dd></div>
        <div><dt className="text-muted-2">Window</dt><dd className="font-mono">{a.window}</dd></div>
        <div><dt className="text-muted-2">Recovery</dt><dd>{a.recovery}</dd></div>
        <div><dt className="text-muted-2">Last fired / cleared</dt><dd>{a.last_fired ? <BstTime iso={a.last_fired} /> : "never"} / {a.last_cleared ? <BstTime iso={a.last_cleared} /> : "never"}</dd></div>
      </dl>
      <p className="mt-2 text-xs"><Link href={`/telemetry?port=metrics&q=${encodeURIComponent(`name=duipata_${a.id === "DuiPataBurnPage" ? "sli_burn" : "worker_heartbeat_timestamp"}`)}`} className="font-medium">Evidence query</Link></p>
    </li>
  )
}

function LlmStatusLine({ llm }: { llm: Health["llm"] }) {
  if (!llm) return null
  const adapter = llm.adapter as string | undefined
  const breaker = llm.breaker as string | undefined
  const fallback = llm.fallback as string | undefined
  const activeProvider = llm.active_provider as string | undefined
  const activeModel = llm.active_model as string | undefined
  const fallbackProvider = llm.fallback_provider as string | undefined
  const fallbackModel = llm.fallback_model as string | undefined
  const primaryBreaker = llm.primary_breaker as string | undefined

  if (!fallbackProvider) {
    return (
      <p className="mt-2 text-xs text-muted-foreground">
        LLM adapter: <span className="font-mono">{adapter}</span>, breaker <span className="font-mono">{breaker}</span> (falls back to {fallback}).
      </p>
    )
  }

  const usingFallback = primaryBreaker === "open" || activeProvider === fallbackProvider
  return (
    <p className="mt-2 text-xs text-muted-foreground">
      LLM: <span className="font-mono">{adapter}</span> · active{" "}
      <span className={cn("font-mono", usingFallback && "font-semibold text-sev-2")}>
        {activeProvider}{activeModel ? ` (${activeModel})` : ""}
      </span>
      {usingFallback ? <span className="ml-1 font-medium text-sev-2">[local fallback]</span> : null}
      {" "}· fallback <span className="font-mono">{fallbackProvider}{fallbackModel ? ` (${fallbackModel})` : ""}</span> → {fallback} · breaker{" "}
      <span className="font-mono">{breaker}</span>.
    </p>
  )
}

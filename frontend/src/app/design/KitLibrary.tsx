/* eslint-disable @next/next/no-img-element -- decorative kit SVGs, not photos */
import { readdirSync } from "node:fs"
import { join } from "node:path"
import { KitIcon } from "@/components/domain/KitIcon"
import { Sprite, SPRITES, type SpriteName } from "@/components/domain/Sprite"
import { ICON_FILES, type IconName } from "@/lib/icon-names"

const pub = (p: string) => readdirSync(join(process.cwd(), "public", p)).filter((f) => f.endsWith(".svg")).sort()
const SEV = ["sev-1", "sev-2", "sev-3", "sev-un"]
const ST = ["detected", "attributing", "attributed", "needs-review", "planning", "awaiting-approval", "executing", "verifying", "resolved", "escalated"].map((s) => `st-${s}`)
const EV = ["ev-implemented", "ev-simulated", "ev-measured", "ev-proposed"]
const SRC = ["src-ai", "src-rule", "src-human", "src-refused"]

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-8 min-w-0">
      <h3 className="dp-caps mb-3 border-b border-line pb-2 text-muted-2">{title}</h3>
      {children}
    </section>
  )
}

/** Everything else in the kit, so each option is seen in context. Wave 1 tracks pick from here. */
export function KitLibrary() {
  const stamps = pub("dp/watermarks").filter((f) => f.startsWith("stamp-"))
  const marks = pub("dp/watermarks").filter((f) => !f.startsWith("stamp-") && !f.startsWith("ground-"))
  const grounds = pub("dp/watermarks").filter((f) => f.startsWith("ground-"))
  const icons = Object.keys(ICON_FILES) as IconName[]
  return (
    <div>
      <Block title="Fonts F6: scale, data and Bangla">
        <p className="num text-5xl">142.0×</p>
        <p className="mt-1 text-2xl font-semibold">The ledger pool was told to accept fewer connections.</p>
        <p className="mt-2">payments-api is returning 503s, and payments-api is healthy.</p>
        <p lang="bn" className="mt-2 text-lg">এসএলও জ্বলছে না: ক্যানারি ব্যর্থ, ব্যবহারকারীরা ঠিক আছেন।</p>
        <p className="mt-2 font-mono text-sm">a41f9c2 · DestinationRule/ledger-service · trafficPolicy.connectionPool.tcp.maxConnections · 4,260 · 0 O</p>
      </Block>

      <Block title="Palette P1: severity, state, evidence label, decision source">
        {[SEV, ST, EV, SRC].map((row, i) => (
          <ul key={i} className="mb-2 flex flex-wrap gap-2">
            {row.map((t) => (
              <li key={t} className="flex items-center gap-2 rounded-sm border px-2 py-1 font-mono text-[11px]" style={{ color: `var(--${t})`, background: `var(--${t}-bg)`, borderColor: `color-mix(in oklab, var(--${t}) 40%, transparent)` }}>
                <span aria-hidden className="size-3 rounded-full" style={{ background: `var(--${t})` }} />{t}
              </li>
            ))}
          </ul>
        ))}
      </Block>

      <Block title="Motion IDs (play on load; under reduced motion they collapse to 1 ms)">
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-md border border-line p-3"><p className="dp-caps text-muted-2">M7 count-up (first reveal only)</p><p className="num m7-count mt-1 text-3xl">4,260</p></div>
          <div className="rounded-md border border-line p-3"><p className="dp-caps mb-2 text-muted-2">M18 guard-check, 8 guards in order</p>
            <ol className="grid grid-cols-2 gap-1 font-mono text-[11px]">{["human_recency", "emergency", "self_heal_ownership", "sync_window", "idempotency", "blast_radius", "autonomy_level", "approval"].map((g, i) => <li key={g} className="m18-guard rounded-sm px-2 py-1" style={{ ["--i" as string]: i }}>{i + 1}. {g}</li>)}</ol></div>
          <div className="rounded-md border border-line p-3"><p className="dp-caps mb-2 text-muted-2">M19 exclusion waterfall</p>
            <div className="h-3 rounded-sm bg-line"><div className="m19-bar h-3 rounded-sm bg-sev-1" style={{ ["--from" as string]: 1, ["--to" as string]: 0.05 }} /></div><p className="mt-1 text-xs text-muted-foreground">14.2% gross → 0.07% net</p></div>
          <div className="rounded-md border border-line p-3"><p className="dp-caps mb-2 text-muted-2">M20 burn-ladder fill, M21 approval hold</p>
            <div className="h-3 rounded-sm bg-line"><div className="m20-fill h-3 rounded-sm bg-brand" style={{ ["--fill" as string]: 0.8 }} /></div>
            <div className="mt-2 h-3 rounded-sm bg-line"><div className="m21-hold h-3 rounded-sm" /></div></div>
        </div>
      </Block>

      <Block title="Cards: tea-chest label (approval) and muster roll (agent steps)">
        <div className="grid gap-6 lg:grid-cols-2">
          <article className="dp-chest">
            <div className="dp-chest__main">
              <div className="dp-chest__top"><span>Tea-chest · approval</span><span>PLAN-R7T2KB</span></div>
              <div className="dp-chest__grade">OPEN REVERT PR<small>class L1 · needs a named human</small></div>
              <p className="dp-chest__args"><b>DestinationRule/ledger-service</b><br /><span className="del">http1MaxPendingRequests: 10</span> → <span className="add">1024</span></p>
            </div>
            <div className="dp-chest__stub"><small>hold to approve</small><span className="dp-btn dp-btn--hold" aria-hidden>APPROVE</span></div>
          </article>
          <table className="dp-muster">
            <caption>Muster roll · agent steps</caption>
            <thead><tr><th>#</th><th>Step</th><th>Guardrail</th></tr></thead>
            <tbody>{[["1", "query_metrics", "tool allow"], ["2", "list_changes", "input allow"], ["3", "propose_attribution", "output allow"], ["4", "propose_plan", "budget allow"]].map((r) => <tr key={r[0]}><td>{r[0]}</td><td>{r[1]}</td><td>{r[2]}</td></tr>)}</tbody>
          </table>
        </div>
      </Block>

      <Block title={`Frame sprites (${Object.keys(SPRITES).length})`}>
        <ul className="grid grid-cols-3 gap-3 sm:grid-cols-5 lg:grid-cols-7">
          {(Object.keys(SPRITES) as SpriteName[]).map((s) => <li key={s} className="flex flex-col items-center gap-1 rounded-md border border-line p-2 text-[10px] text-muted-2"><Sprite name={s} size={40} label={s} />{s}</li>)}
        </ul>
      </Block>

      <Block title={`Watermarks: ${marks.length} designs, ${grounds.length} grounds, ${stamps.length} stamps`}>
        <ul className="grid grid-cols-3 gap-3 sm:grid-cols-5">
          {[...marks, ...grounds].map((f) => (
            <li key={f} className="flex flex-col gap-1 text-[10px] text-muted-2">
              <span aria-hidden className="block h-16 rounded-md border border-line bg-brand/60" style={{ maskImage: `url(/dp/watermarks/${f})`, WebkitMaskImage: `url(/dp/watermarks/${f})`, maskSize: "cover", WebkitMaskSize: "cover" }} />{f.replace(".svg", "")}
            </li>
          ))}
        </ul>
        <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {stamps.map((f) => <li key={f} className="flex flex-col items-center gap-1 text-[10px] text-muted-2"><img src={`/dp/watermarks/${f}`} alt="" className="h-14 w-auto" />{f.replace("stamp-", "").replace(".svg", "")}</li>)}
        </ul>
      </Block>

      <Block title="Illustrations A1-A6 and patterns A7-A12">
        <ul className="grid grid-cols-3 gap-3 sm:grid-cols-6">
          {pub("illustrations").map((f) => <li key={f} className="flex flex-col items-center gap-1 text-[10px] text-muted-2"><img src={`/illustrations/${f}`} alt="" className="h-20 w-auto text-brand" />{f.replace(".svg", "")}</li>)}
        </ul>
        <ul className="mt-4 grid grid-cols-3 gap-3 sm:grid-cols-6">
          {[7, 8, 9, 10, 11, 12].map((n) => <li key={n} className={`pattern-A${n} flex h-16 items-end rounded-md border border-line p-1 text-[10px] text-muted-2`}>A{n}</li>)}
        </ul>
      </Block>

      <Block title={`All ${icons.length} icons`}>
        <ul className="grid grid-cols-4 gap-2 sm:grid-cols-6 lg:grid-cols-8">
          {icons.map((i) => <li key={i} className="flex min-h-14 flex-col items-center justify-center gap-1 rounded-md border border-line p-1 text-center text-[9px] text-muted-2"><KitIcon name={i} size={24} className="text-ink" />{i.replace(/^d[pg]-/, "")}</li>)}
        </ul>
      </Block>
    </div>
  )
}

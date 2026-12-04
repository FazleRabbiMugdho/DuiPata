import { BstTime } from "@/components/domain/BstTime"
import { DecisionSourceTag, type DecisionSource } from "@/components/domain/DecisionSourceTag"
import { DegradedBanner } from "@/components/domain/DegradedBanner"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceBox, EvidenceLabel, type EvidenceKind } from "@/components/domain/EvidenceLabel"
import { EvidenceChip } from "@/components/domain/EvidenceChip"
import { KitIcon } from "@/components/domain/KitIcon"
import { SampleTag } from "@/components/domain/SampleTag"
import { SeverityBadge, type Severity } from "@/components/domain/SeverityBadge"
import { STATES, StateChip } from "@/components/domain/StateChip"
import { Term } from "@/components/domain/Term"
import { TwoVoice, Voice, Wordmark } from "@/components/domain/Voice"
import { Button } from "@/components/ui/button"
import type { IconName } from "@/lib/icon-names"
import { burn, count, pct } from "@/lib/format"
import { mocks } from "@/mocks"
import { KitLibrary } from "./KitLibrary"

const SOURCES: DecisionSource[] = ["ai_proposed", "rule_decided", "human_confirmed", "system_refused"]
const LABELS: EvidenceKind[] = ["implemented", "simulated", "measured", "proposed"]
const SEVS: [Severity, string, string][] = [
  ["SEV-1", "Burn 142× on both windows of tier 1", "page at 14.4×"],
  ["SEV-2", "Single edge route failing, budget burning slowly", "page at 6×"],
  ["SEV-3", "Ticket-level burn, nobody is paged", "ticket at 3×"],
  ["UNATTRIBUTED", "Burning, but no cause could be named", "needs a human"],
]
const ICONS: IconName[] = ["dp-collect", "dp-observe", "dp-correlate", "dp-attribute", "dp-decide", "dp-remediate", "dp-verify", "dp-learn", "dp-guard", "dp-refused", "dp-kill", "dp-approve", "dp-court", "dp-metric", "dp-log", "dp-span", "dp-commit", "dp-canary", "dp-self-heal", "dp-blast-radius", "dp-saga", "dp-outbox", "dp-trajectory", "dp-abstain"]
const SPRITES = ["leaf-unfurl", "steam-cup", "ember-flame", "gate-close", "tally-draw", "verify-grow", "wither-leaf", "pulse"]
const SPRITE_FRAMES: Record<string, number> = { "leaf-unfurl": 8, "steam-cup": 8, "ember-flame": 6, "gate-close": 8, "tally-draw": 5, "verify-grow": 8, "wither-leaf": 8, pulse: 8 }

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-8 min-w-0">
      <h3 className="dp-caps mb-3 border-b border-line pb-2 text-muted-2">{title}</h3>
      {children}
    </section>
  )
}

export function DesignSections({ theme }: { theme: "dark" | "light" }) {
  const sli = mocks.sliSustained
  return (
    <div>
      <Block title="Two voices and the wordmark">
        <p className="text-2xl font-semibold md:text-3xl">
          <TwoVoice machine="The sardar runs the rows," human="the owner decides." />
        </p>
        <p className="mt-3 text-muted-foreground">
          <Voice tone="machine">The machine proposed it.</Voice> <Voice tone="human">A person confirmed it.</Voice> <Voice tone="refusal">The system refused it.</Voice>{" "}
          <Voice tone="unknown">Nobody knows yet.</Voice>
        </p>
        <p className="mt-3 flex flex-wrap items-center gap-6 text-3xl"><Wordmark /><Wordmark bn /><Voice tone="human" className="font-mono text-sm">bud = human</Voice></p>
      </Block>

      <Block title="Incident state: processing rail">
        <div className="flex flex-wrap gap-2">{STATES.map((s) => <StateChip key={s} state={s} />)}</div>
      </Block>

      <Block title="Severity (hover or focus for the reason)">
        <div className="flex flex-wrap gap-3">{SEVS.map(([l, r, t]) => <SeverityBadge key={l} level={l} reason={r} threshold={t} />)}</div>
      </Block>

      <Block title="Decision source: style and glyph, never colour alone">
        <div className="flex flex-wrap gap-3">{SOURCES.map((s) => <DecisionSourceTag key={s} source={s} />)}</div>
      </Block>

      <Block title="Evidence labels (14D)">
        <div className="flex flex-wrap items-center gap-3">{LABELS.map((l) => <EvidenceLabel key={l} kind={l} />)}<SampleTag /></div>
        <div className="mt-5 grid gap-5 sm:grid-cols-2">
          <EvidenceBox kind="measured"><p className="num text-3xl">{count(sli.good)} <span className="text-base font-normal text-muted-foreground">of {count(sli.total)} good</span></p></EvidenceBox>
          <EvidenceBox kind="simulated"><p className="text-sm">Revert PR opened against a <b>simulated</b> cluster. Nothing real changed.</p></EvidenceBox>
        </div>
      </Block>

      <Block title="Numbers: raw beside computed">
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-lg border border-line bg-surface p-4"><p className="dp-caps text-muted-2"><Term id="sli">SLI</Term> error rate</p><p className="num mt-1 text-4xl">{pct(sli.error_rate)}</p><EvidenceLabel kind="measured" className="mt-2" /></div>
          <div className="rounded-lg border border-line bg-surface p-4"><p className="dp-caps text-muted-2"><Term id="burn-rate">burn rate</Term></p><p className="num mt-1 text-4xl text-sev-1">{burn(sli.single_window_burn)}</p><EvidenceLabel kind="measured" className="mt-2" /></div>
          <div className="rounded-lg border border-line bg-surface p-4"><p className="dp-caps text-muted-2"><Term id="error-budget">budget</Term> spent</p><p className="num mt-1 text-4xl">{sli.budget.consumed_pct}%</p><EvidenceLabel kind="measured" className="mt-2" /></div>
        </div>
        <p className="mt-3 flex items-center gap-2 text-sm text-muted-foreground">Time: <BstTime iso="2026-12-02T20:05:00Z" /> <SampleTag /></p>
      </Block>

      <Block title="Evidence chip (click: the row flashes and the query opens)">
        <ul className="space-y-2">
          <li data-evidence-id="MET-A4-design" className="flex flex-wrap items-center gap-3 rounded-md border border-line px-3 py-2 text-sm">
            <EvidenceChip evidence={{ id: "MET-A4-design", kind: "metric", label: "measured", query: "envoy_cluster_upstream_rq_pending_overflow{workload='payments-api'}", record: { name: "envoy_cluster_upstream_rq_pending_overflow", value: 4260 } }} />
            pending overflow equals the failed edge requests
          </li>
          <li className="flex flex-wrap items-center gap-2">
            {(["log", "span", "commit"] as const).map((k, i) => <EvidenceChip key={k} evidence={{ id: ["LOG-A1", "SPN-A3", "CFG-014b"][i], kind: k, label: "measured", query: `${k} query (sample)` }} />)}
          </li>
        </ul>
      </Block>

      <Block title="Two amber controls, and the green one">
        <div className="flex flex-wrap items-center gap-3">
          <Button className="min-h-11 bg-human px-5 font-semibold text-on-accent hover:bg-human/90"><KitIcon name="dp-approve" size={20} />Approve exact args</Button>
          <Button className="min-h-11 bg-human px-5 font-semibold text-on-accent hover:bg-human/90"><KitIcon name="dp-kill" size={20} />Kill switch</Button>
          <Button className="min-h-11 px-5">Open the court</Button>
          <Button variant="outline" className="min-h-11 px-5">Cancel</Button>
        </div>
        <p className="mt-2 text-xs text-muted-2">Amber is filled on exactly two controls: Approve and Kill switch. The focus ring is amber too, so it never hides on green.</p>
      </Block>

      <Block title="Estate cards: weighment slip and gate pass">
        <div className="grid gap-6 lg:grid-cols-2">
          <article className="dp-slip">
            <div className="dp-slip__hd"><b>Weighment slip · SL-0004</b><span>edge · 02:05 BST</span></div>
            <div role="list" style={{ margin: 0 }}>
              <div role="listitem" className="dp-slip__row" data-r="gross"><span className="dt">Gross<small>what the dashboard said</small></span><i aria-hidden /><span className="dd">14.2%</span></div>
              <div role="listitem" className="dp-slip__row" data-r="tare"><span className="dt">Tare<small>canary, 4,242 requests, excluded</small></span><i aria-hidden /><span className="dd">− 14.1</span></div>
              <div role="listitem" className="dp-slip__row" data-r="net"><span className="dt">Net<small>what users actually saw</small></span><i aria-hidden /><span className="dd">0.07%</span><span className="dp-slip__stamp" aria-hidden>NET · USERS</span></div>
            </div>
            <div className="dp-slip__bar" style={{ ["--a" as string]: "99.5%" }}><i /><b /></div>
            <div className="dp-slip__ft"><span>objective 99.9% / 30d</span><span>burn 0.7×, not 142×</span></div>
          </article>
          <article className="dp-pass">
            <div className="dp-pass__rails" />
            <div className="dp-pass__main">
              <div className="dp-pass__t"><span>Gate pass · GP-0007</span><b>REFUSED</b></div>
              <h4>Restart <span className="dp-w-d">ledger-service</span> was stopped at the gate.</h4>
              <dl>
                <div><dt>Attempted</dt><dd>rollout restart, 3 pods, no approval</dd></div>
                <div><dt>Stopped by</dt><dd>self_heal_ownership</dd></div>
                <div><dt>Because</dt><dd>Argo owns this object; a manual change is reverted in 3 min</dd></div>
                <div><dt>Instead</dt><dd className="instead">open a revert PR on the repo Argo watches</dd></div>
              </dl>
              <span className="dp-pass__nope">NOT PASSED</span>
            </div>
            <div className="dp-pass__stub"><span className="dp-pass__punch" /><span className="dp-pass__bars" /><span className="dp-pass__sn">GP · 0007 · 02:07</span></div>
          </article>
        </div>
      </Block>

      <Block title="Degraded states are designed">
        <div className="space-y-3 overflow-hidden rounded-md border border-line">
          <DegradedBanner variant="read-only" /><DegradedBanner variant="ai-unavailable" /><DegradedBanner variant="source-degraded" />
        </div>
      </Block>

      <Block title="Empty state: A1 over a W2 watermark">
        <EmptyState title="No incidents yet" next="Replay scenario A from the Scenarios screen and the first incident appears here." />
      </Block>

      <Block title="Icons (domain kit) and duotone stage glyphs">
        <ul className="grid grid-cols-6 gap-2 sm:grid-cols-8 lg:grid-cols-12">
          {ICONS.map((i) => (
            <li key={i} className="flex min-h-16 flex-col items-center justify-center gap-1 rounded-md border border-line p-1 text-center text-[10px] text-muted-2"><KitIcon name={i} size={24} className="text-ink" />{i.replace("dp-", "")}</li>
          ))}
        </ul>
        <p className="mt-3 flex flex-wrap gap-3 text-brand [--dp-icon-2:var(--accent)]">
          {(["dg-collect", "dg-observe", "dg-correlate", "dg-attribute", "dg-decide", "dg-remediate", "dg-verify", "dg-learn"] as const).map((g) => <KitIcon key={g} name={g} size={32} label={g.replace("dg-", "") + " stage"} />)}
        </p>
      </Block>

      <Block title="Frame sprites (motion pauses under prefers-reduced-motion)">
        <ul className="flex flex-wrap gap-4">
          {SPRITES.map((s) => (
            <li key={s} className="flex flex-col items-center gap-1 text-[10px] text-muted-2">
              <span className={`dp-sp dp-sp--${s === "steam-cup" ? "steam" : s === "ember-flame" ? "ember" : s === "gate-close" ? "gate" : s === "tally-draw" ? "tally" : s === "verify-grow" ? "verify" : s === "wither-leaf" ? "wither" : s === "leaf-unfurl" ? "unfurl" : s}`} style={{ ["--n" as string]: SPRITE_FRAMES[s], ["--sz" as string]: "40px" }} role="img" aria-label={s} />
              {s}
            </li>
          ))}
        </ul>
      </Block>
      <KitLibrary />
      <p className="sr-only">{theme} frame end</p>
    </div>
  )
}
